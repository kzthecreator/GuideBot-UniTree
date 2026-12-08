"""Recorded StepFun stream source and deterministic, device-free gesture replay.

prepare/replay/align never call an API or import ROS/audio SDKs. Only the
explicit plan command calls the DeepSeek action API. Text deltas keep exact contents;
PCM is the saved post-resample/gain speaker reference, split by cloud packet sizes.
"""
import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time
import wave

sys.path.insert(0,str(Path(__file__).resolve().parents[3]))

DEFAULT_SESSION=Path.home()/'.local/state/guidebot/ros2/foxy-wo5jq702/session'
DEFAULT_OUTPUT=Path.home()/'.local/state/guidebot/experiments/wo5jq702-stream'


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def write_json(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def build_fixture(session,output):
    """Validate and export immutable input evidence; never invent missing text/audio."""
    from GuideBot.actions.catalog import Catalog, units_for
    from GuideBot.actions.timing import phases
    session=Path(session);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    events=read_jsonl(session/'events.jsonl')
    index=read_jsonl(session/'audio-index.jsonl')
    summary=json.loads((session/'gesture-summary.json').read_text())
    with wave.open(str(session/'speaker-16k.wav'),'rb') as source:
        if (source.getframerate(),source.getnchannels(),source.getsampwidth())!=(16000,1,2):
            raise ValueError('Expected mono PCM16/16000 speaker reference')
        pcm=source.readframes(source.getnframes())
    manifest=dict(version=1,source=str(session),audio_kind='post_resample_fixed_gain_speaker_reference',
                  sample_rate=16000,raw_stepfun_24k_available=False,responses=[],stream=[],timing_assets={})
    catalog=Catalog()
    for name,asset in catalog.assets.items():
        times=asset['metadata'].get('keyframe_times_ms')
        if not times:
            times=[0.]
            for duration,_ in asset['points'][1:]:times.append(times[-1]+duration)
        weights=asset['metadata'].get('timing_profile',{}).get('frame_weights')
        if weights:
            positions=[0.]
            for weight in weights:positions.append(positions[-1]+weight/sum(weights))
        else:positions=[(t-times[0])/(times[-1]-times[0]) if times[-1]>times[0] else 0. for t in times]
        entry,core,hold=phases(asset)
        manifest['timing_assets'][name]=dict(entry=entry,core=core,hold=hold,positions=positions,
            metadata_sha256=hashlib.sha256(json.dumps(asset['metadata'],sort_keys=True).encode()).hexdigest())
    for number,row in enumerate(summary['responses'],1):
        rid=row['response_id']; es=[e for e in events if e.get('response_id')==rid]
        final=next(e for e in es if e['type']=='response.audio_transcript.done')['transcript']
        deltas=[e for e in es if e['type']=='response.audio_transcript.delta']
        if not deltas or ''.join(e['delta'] for e in deltas)!=final:
            raise ValueError('Exact recorded text deltas do not reconstruct final text: '+rid)
        slices=[e for e in index if e['track']=='speaker' and e.get('response_id')==rid]
        if not slices or any(e.get('code')!=0 for e in slices):
            raise ValueError('Missing/failed speaker reference: '+rid)
        audio=b''.join(pcm[e['sample_offset']*2:(e['sample_offset']+e['samples'])*2] for e in slices)
        packets=[e for e in es if e['type']=='response.audio.delta']
        raw_bytes=sum(e['audio_bytes'] for e in packets)
        # 24k mono PCM16 -> 16k; reject interrupted/incomplete captures.
        if len(audio)//2 != (raw_bytes+1)//3:
            raise ValueError('Cloud audio and submitted reference lengths differ: '+rid)
        wav_name='reply-%02d.wav'%number
        with wave.open(str(output/wav_name),'wb') as dest:
            dest.setparams((1,2,16000,0,'NONE','not compressed'));dest.writeframes(audio)
        units=units_for(final)
        response=dict(number=number,response_id=rid,text=final,audio=wav_name,
            samples=len(audio)//2,duration_s=len(audio)/32000,sha256=hashlib.sha256(audio).hexdigest(),
            playback_elapsed=next(e['elapsed'] for e in es if e['type']=='client.playback.started'),
            planner_requests=row['planner_requests'],candidates=row['candidates'],scheduled=row['scheduled'],
            skipped=row['skipped'],commands=row['dispatched'],completed=row['completed'])
        manifest['responses'].append(response)
        used=0;raw_total=0
        for e in es:
            kind=e['type'];payload={}
            if kind=='response.audio.delta':
                raw_total+=e['audio_bytes'];end=(raw_total+1)//3
                payload=dict(offset=used,samples=end-used,original_audio_bytes=e['audio_bytes']);used=end
                action='audio'
            elif kind=='response.audio_transcript.delta':action='text_delta';payload=dict(text=e['delta'])
            elif kind=='response.audio_transcript.done':action='text';payload=dict(text=e['transcript'])
            elif kind=='client.cloud-done':action='done'
            elif kind=='client.playback.started':action='playback'
            elif kind=='client.playback.drained_estimated':action='cancel';payload=dict(reason='recorded_playback_drained')
            elif kind=='client.alignment.starts':action='alignment';payload=dict(version=e['version'],anchors=e['anchors'])
            elif kind=='client.gesture.planned':
                action='plan';payload={k:e[k] for k in ('job_id','request_id','action','keyframes','hold_s')}
            elif kind=='client.gesture.completed':action='completed';payload=dict(job_id=e['job_id'])
            else:continue
            manifest['stream'].append(dict(at=e['elapsed'],kind=action,response_id=rid,**payload))
        if used!=len(audio)//2:raise ValueError('Audio packet split lost samples')
    manifest['stream'].sort(key=lambda e:e['at'])
    manifest['origin_elapsed']=manifest['stream'][0]['at']
    for event in manifest['stream']:event['at']-=manifest['origin_elapsed']
    write_json(output/'fixture.json',manifest)
    return manifest


def stream_inputs(directory,wall_clock=False):
    """Yield arrival-ordered events with real PCM bytes for downstream experiments.

    Virtual replay uses `at`; wall-clock replay sleeps only until recorded arrival.
    Neither path plays audio. A consumer can route text/audio/done into the current
    StreamingTimestamps worker, and text/playback/alignment into GestureService.
    """
    directory=Path(directory);manifest=json.loads((directory/'fixture.json').read_text())
    audio={}
    for response in manifest['responses']:
        with wave.open(str(directory/response['audio']),'rb') as source:
            data=source.readframes(source.getnframes())
        if hashlib.sha256(data).hexdigest()!=response['sha256']:raise ValueError('Fixture audio changed')
        audio[response['response_id']]=data
    started=time.monotonic()
    for stored in manifest['stream']:
        event=dict(stored)
        if wall_clock:
            while event['at']>time.monotonic()-started:
                time.sleep(min(.02,event['at']-(time.monotonic()-started)))
        if event['kind']=='audio':
            begin=event['offset']*2;event['pcm']=audio[event['response_id']][begin:begin+event['samples']*2]
            if len(event['pcm'])!=event['samples']*2:raise ValueError('Incomplete audio packet')
        yield event


def replay(directory,wall_clock=False,anchor_grace=False):
    """Replay logged normalized intents/anchors through today's actual Scheduler."""
    from GuideBot.actions.catalog import Catalog
    from GuideBot.actions.scheduler import Scheduler
    directory=Path(directory);fixture=json.loads((directory/'fixture.json').read_text())
    now=[0.];output=[];texts={};audio_counts=collections.Counter();delta_text={}
    scheduler=Scheduler(Catalog(),lambda kind,**fields:output.append(dict(at=now[0],kind=kind,**fields)),clock=lambda:now[0],anchor_grace=anchor_grace)
    inputs=[]
    def tick():
        # Historical completion callbacks refer to the OLD timetable. Under
        # rebasing, use explicitly estimated completion of the new command.
        active=scheduler.active
        if anchor_grace and active and now[0] >= active['busy_until']:
            scheduler.execution_result(active['job'].id,True)
        scheduler.tick()
    for event in stream_inputs(directory,wall_clock):
        while now[0]+.01<event['at']:now[0]+=.01;tick()
        now[0]=event['at'];rid=event['response_id'];kind=event['kind']
        inputs.append({k:v for k,v in event.items() if k!='pcm'})
        if kind=='audio':audio_counts[rid]+=len(event['pcm'])//2
        elif kind in {'text_delta','text'}:
            if kind=='text_delta':
                delta_text[rid]=delta_text.get(rid,'')+event['text'];texts[rid]=delta_text[rid]
            else:
                if delta_text.get(rid)!=event['text']:raise ValueError('Delta mismatch during replay')
                texts[rid]=event['text']
            scheduler.text(rid,texts[rid])
        elif kind=='playback':scheduler.playback(rid,now[0])
        elif kind=='alignment':scheduler.alignment(rid,event)
        elif kind=='plan':
            row={k:event[k] for k in ('action','keyframes','hold_s')}
            reply=scheduler.reply(rid)
            plan=scheduler.catalog.validate(row,range(len(reply.units)),[])
            scheduler.add(rid,plan,reply.units,request_id=event['request_id'])
        elif kind=='completed' and not anchor_grace:scheduler.execution_result(event['job_id'],True)
        elif kind=='cancel':scheduler.cancel(rid,event['reason'])
        tick()
    counts=collections.Counter(e['kind'] for e in output)
    reasons=collections.Counter(e['reason'] for e in output if e['kind']=='gesture.skipped')
    expected=collections.Counter(e['reason'] for r in fixture['responses'] for e in r['skipped'])
    if not anchor_grace and reasons!=expected:raise AssertionError(('Historical skip classifications changed',dict(reasons),dict(expected)))
    commands=[e for e in output if e['kind']=='gesture.command']
    historical=[c for r in fixture['responses'] for c in r['commands']]
    if not anchor_grace and [(c['response_id'],c['action']) for c in commands]!=[(c['response_id'],c['action']) for c in historical]:
        raise AssertionError('Dispatched action sequence differs from capture')
    for r in fixture['responses']:
        assert audio_counts[r['response_id']]==r['samples']
    result=dict(stepfun_requests=0,deepseek_requests=0,audio_played=False,robot_connected=False,
                wall_clock=wall_clock,anchor_grace=anchor_grace,estimated_completion=anchor_grace,counts=counts,skip_reasons=reasons,
                grace_commands=sum(c.get('alignment_mode') == 'sentence_grace' for c in commands),
                audio_samples=dict(audio_counts),exact_text_deltas=True,
                normalized_intents_not_raw_deepseek_sse=True,source=fixture['source'])
    if anchor_grace:
        directory=directory/'anchor-grace';directory.mkdir(exist_ok=True)
    write_json(directory/'replay-result.json',result)
    write_json(directory/'replay-events.json',output)
    write_json(directory/'replay-inputs.json',inputs)
    return result


def align_stream(directory):
    """Recompute current GPU punctuation timestamps at original packet arrivals."""
    from GuideBot.conversation.alignment.timestamps import StreamingTimestamps
    from GuideBot.actions.timing import ALIGNMENT_OPTIONS, BACKEND_OPTIONS
    directory=Path(directory)
    fixture=json.loads((directory/'fixture.json').read_text())
    output=directory/'gpu-alignment';output.mkdir(exist_ok=True)
    received=[];completed=set();lock=threading.Lock()
    def observe(kind,**fields):
        with lock:
            received.append(dict(kind=kind,**fields))
            if kind=='alignment.final':completed.add(fields['response_id'])
    worker=StreamingTimestamps(output,observe,alignment_options=dict(ALIGNMENT_OPTIONS),
                               backend_options=dict(BACKEND_OPTIONS))
    delivered=[]
    try:
        worker.start()
        origin=time.monotonic()
        for event in stream_inputs(directory,wall_clock=True):
            kind=event['kind'];rid=event['response_id']
            if kind in {'text_delta','text'}:worker.send(kind,rid,event['text'])
            elif kind=='audio':worker.send('audio',rid,event['pcm'])
            elif kind=='done':worker.send('done',rid)
            else:continue
            delivered.append(dict(at=event['at'],actual_at=time.monotonic()-origin,
                                  kind=kind,response_id=rid,samples=event.get('samples')))
        deadline=time.monotonic()+20
        while len(completed)<len(fixture['responses']) and time.monotonic()<deadline:
            time.sleep(.02)
    finally:
        worker.close()
        write_json(output/'events.json',received)
        write_json(output/'delivery.json',delivered)
    finals=[e for e in received if e['kind']=='alignment.final']
    result=dict(stepfun_requests=0,deepseek_requests=0,audio_played=False,
                alignment_options=ALIGNMENT_OPTIONS,backend_options=BACKEND_OPTIONS,
                finals=[dict(response_id=e['response_id'],units=len(e['timestamps']),
                             total_units=e['total_units']) for e in finals],
                warnings=[e for e in received if e['kind'] in {'alignment.warning','alignment.error'}])
    write_json(output/'result.json',result)
    if len(finals)!=len(fixture['responses']) or any(len(e['timestamps'])!=e['total_units'] for e in finals):
        raise AssertionError('Incomplete replay alignment; inspect '+str(output/'result.json'))
    return result


def plan_stream(directory):
    """Explicit opt-in: new DeepSeek action planning, still no StepFun or devices."""
    from dotenv import load_dotenv
    from GuideBot.actions.catalog import Catalog
    from GuideBot.actions.semantic_planner import SemanticPlanner
    from GuideBot.actions.service import GestureService
    config_base=Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))
    config=Path(os.environ.get('GUIDEBOT_CONFIG_FILE',config_base/'guidebot/conversation.env'))
    load_dotenv(config,override=False,interpolate=False)  # No StepFun credential required.
    directory=Path(directory)
    output=directory/('deepseek-'+str(time.time_ns()));output.mkdir()
    events=[];timers=[];service=None
    def observe(kind,**fields):
        events.append(dict(kind=kind,**fields))
        if kind=='gesture.command' and fields.get('response_id')!='__scheduler__':
            delay=max(0,fields['end_monotonic']-time.monotonic())
            timer=threading.Timer(delay,lambda:service.submit('execution_result',
                fields['response_id'],job_id=fields['job_id'],success=True,reason='simulated_deadline'))
            timer.daemon=True;timers.append(timer);timer.start()
    planner=SemanticPlanner(Catalog(),provider='deepseek')
    if isinstance(getattr(planner,'instruct',None),str):
        (output/'planner-prompt.txt').write_text(planner.instruct)
    write_json(output/'input-provenance.json',dict(fixture=str(directory/'fixture.json'),
        fixture_sha256=hashlib.sha256((directory/'fixture.json').read_bytes()).hexdigest()
            if (directory/'fixture.json').exists() else None,
        alignment='recorded',execution='simulation_only'))
    service=GestureService(output,observe,catalog=planner.catalog,planner=planner,execution_mode='simulation')
    try:
        service.start()
        for event in stream_inputs(directory,wall_clock=True):
            kind=event['kind'];rid=event['response_id']
            if kind in {'text_delta','text'}:service.submit(kind,rid,text=event['text'])
            elif kind=='done':service.submit('done',rid)
            elif kind=='playback':service.submit('playback',rid,origin=time.monotonic())
            elif kind=='alignment':service.submit('alignment',rid,version=event['version'],anchors=event['anchors'])
            elif kind=='cancel':service.submit('cancel',rid,reason=event['reason'])
            # PCM packets are available here, but this isolated planner experiment
            # uses recorded anchors and never submits PCM to an audio device.
        time.sleep(.1)
    finally:
        service.close()
        for timer in timers:timer.cancel()
    result=dict(directory=str(output),stepfun_requests=0,
        deepseek_requests=sum(e['kind']=='gesture.planner_started' for e in events),
        audio_played=False,robot_connected=False,alignment='recorded',
        execution='simulation_only',prompt='GuideBot/actions/prompts/prompt.md')
    write_json(output/'experiment.json',result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['prepare','replay','align','plan'],
        help='plan explicitly calls DeepSeek action API; other commands never call any API')
    parser.add_argument('--session',type=Path,default=DEFAULT_SESSION)
    parser.add_argument('--output',type=Path,default=DEFAULT_OUTPUT)
    parser.add_argument('--wall-clock',action='store_true',help='Preserve real arrival delays; no sound or network')
    parser.add_argument('--anchor-grace',action='store_true',help='Replay bounded sentence grace instead of asserting historical decisions')
    args=parser.parse_args()
    if args.command=='prepare':
        value=build_fixture(args.session,args.output)
        print(json.dumps(dict(directory=str(args.output),responses=len(value['responses']),
            text_deltas=sum(e['kind']=='text_delta' for e in value['stream']),
            audio_deltas=sum(e['kind']=='audio' for e in value['stream'])),ensure_ascii=False))
    elif args.command=='align':print(json.dumps(align_stream(args.output),ensure_ascii=False,indent=2))
    elif args.command=='plan':print(json.dumps(plan_stream(args.output),ensure_ascii=False,indent=2))
    else:print(json.dumps(replay(args.output,args.wall_clock,args.anchor_grace),ensure_ascii=False,indent=2))


if __name__=='__main__':main()

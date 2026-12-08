"""Enter plays audio1/audio2; first live DeepSeek pass is cached for API-free reuse."""
import argparse
import audioop
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CACHE = Path(os.environ.get('XDG_STATE_HOME', Path.home()/'.local/state'))/'guidebot/audio-buttons'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def load_track(directory, name):
    import soundfile as sf
    audio=directory/(name+'.mp3')
    if not audio.exists():audio=directory/(name+'.wav')
    text_path=directory/(name+'.md')
    text = text_path.read_text(encoding='utf-8-sig').strip()
    if not text or len(text) > 12000:
        raise ValueError('Text must contain 1..12000 characters: '+str(text_path))
    samples, rate = sf.read(str(audio), dtype='int16', always_2d=True)
    if samples.shape[1] not in (1, 2):
        raise ValueError('Audio must be mono or stereo')
    pcm = samples.astype('<i2').tobytes()
    if samples.shape[1] == 2:
        pcm = audioop.tomono(pcm, 2, .5, .5)
    if rate != 16000:
        pcm, _ = audioop.ratecv(pcm, 2, 1, rate, 16000, None)
    if not 0 < len(pcm) <= 300*32000:
        raise ValueError('Audio must be 0..300 seconds')
    return dict(name=name, audio=str(audio), text=text, pcm=pcm,
                duration_s=len(pcm)/32000,
                source=digest(dict(audio_sha256=hashlib.sha256(audio.read_bytes()).hexdigest(),
                                   text=text)))


def catalog_signature(catalog):
    from GuideBot.actions.core_timing import transition_policy
    return digest(dict(timing_contract=4,transition_policy=transition_policy(),assets={name:dict(metadata=a['metadata'], points=a['points'])
                   for name,a in sorted(catalog.assets.items())}))


def packets_for(track, cached=False):
    rid = track['name']
    packets = [dict(kind='prepared' if cached else 'text', response_id=rid, at=0., text=track['text'])]
    if not cached:
        packets.append(dict(kind='done', response_id=rid, at=0.))
    for offset in range(0, len(track['pcm']), 6400):
        packets.append(dict(kind='audio', response_id=rid, at=offset/32000,
                            pcm=track['pcm'][offset:offset+6400]))
    return packets


def prepared_timeline(commands, catalog):
    """Encode accepted wall-clock trajectories in the existing prepared protocol.

    Synthetic local anchors are a timing carrier, NOT transcript alignment.
    First/last physical frames preserve the exact core scale of the live pass.
    The original transcript and live commands remain in the cache separately.
    """
    from GuideBot.task.guide.gestures import validate_segment
    from GuideBot.actions.timing import compile_intent
    text = ''; anchors = []; plans = []
    for row in commands:
        asset = catalog.assets[row['action']]
        frames = [(0, row['arrival_s'])]
        if asset['frames'] > 1:
            intervals=row.get('frame_durations_s')
            if intervals:
                if len(intervals)!=asset['frames']-1 or any(v<=0 for v in intervals) or abs(sum(intervals)-row['core_s'])>1e-6:raise ValueError('Invalid cached frame intervals')
                at=row['arrival_s']
                for frame,dt in enumerate(intervals,1):
                    at+=dt;frames.append((frame,at))
            else:frames.append((asset['frames']-1, row['arrival_s']+row['core_s']))
        keyframes = []
        for frame, at in frames:
            i = len(anchors)
            text += '动'
            anchors.append(dict(index=i, text='动', text_offset=i, start=at))
            keyframes.append(dict(frame=frame, unit=i))
        plans.append(dict(action=row['action'],keyframes=keyframes,hold_s=row['hold_s'],transition_s=round(row['arrival_s']-row['start_s'],6)))
    segment = dict(text=text, anchors=anchors, plans=plans)
    if not plans:
        raise ValueError('No successful live actions; cache not saved. Inspect the session logs.')
    validate_segment(segment, catalog)
    indexed = {a['index']: a for a in anchors}
    for row, plan in zip(commands, plans):
        timing = compile_intent(catalog.assets[plan['action']], plan['keyframes'], indexed,plan['hold_s'],transition_s=plan['transition_s'])
        for field, computed in [('start_s', 'start_s'), ('arrival_s', 'arrival_s'),
                                ('end_s', 'deadline_s'), ('core_s', 'core_s'), ('hold_s', 'hold_s')]:
            if (type(row[field]) not in (int, float)
                    or not math.isclose(row[field], timing[computed], abs_tol=1e-6)):
                raise ValueError('Cached command has inconsistent '+field)
    return segment


def cache_from_session(directory, track, catalog):
    events = [json.loads(line) for line in (directory/'recorded-playback.jsonl').read_text().splitlines()]
    rid = track['name']
    origin = next(e['monotonic'] for e in events
                  if e['kind']=='playback.started' and e.get('response_id')==rid)
    completed = {e['job_id'] for e in events if e['kind']=='gesture.execution_result'
                 and e.get('response_id')==rid and e.get('success') is True}
    commands = {}
    for e in events:
        if (e['kind'] != 'gesture.command' or e.get('response_id') != rid
                or e.get('timing_mode') != 'semantic_keyframes' or e['job_id'] not in completed):
            continue
        commands[e['job_id']] = dict(action=e['action'],
            start_s=e['start_monotonic']-origin, arrival_s=e['arrival_monotonic']-origin,
            end_s=e['end_monotonic']-origin, core_s=e['core_s'], hold_s=e['hold_s'],frame_durations_s=e.get('frame_durations_s'))
    rows = sorted(commands.values(), key=lambda r:r['start_s'])
    summary = json.loads((directory/'gesture-summary.json').read_text())
    response = next(r for r in summary['responses'] if r['response_id']==rid)
    return dict(version=1, source=track['source'], catalog=catalog_signature(catalog),
                original_text=track['text'], source_session=str(directory),
                duration_s=track['duration_s'], commands=rows,
                candidates=response.get('candidates', []), skipped=response.get('skipped', []),
                prepared=prepared_timeline(rows, catalog))


def read_cache(path, track, catalog):
    from GuideBot.task.guide.gestures import validate_segment
    if not path.exists():
        return None
    value = json.loads(path.read_text())
    if (value.get('version') != 1 or value.get('source') != track['source']
            or value.get('catalog') != catalog_signature(catalog)):
        raise ValueError('Cache is stale: '+str(path)+'; use --refresh to regenerate explicitly')
    validate_segment(value['prepared'], catalog)
    # Reject disagreement between the readable list and the execution document.
    if value['prepared'] != prepared_timeline(value['commands'], catalog):
        raise ValueError('Cache timing document does not match commands')
    return value


def save_cache(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix=path.name+'.', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as output:
            json.dump(value, output, ensure_ascii=False, indent=2, allow_nan=False)
        os.replace(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def plan_offline(track, anchors, rows, catalog, directory, inference):
    """Compile model candidates at a virtual playback origin; no executor."""
    from GuideBot.actions.scheduler import Scheduler
    from GuideBot.actions.semantic import bind_keyframes, Chunk
    events=[]; clock=[0.]
    scheduler=Scheduler(catalog, lambda kind,**fields:events.append(dict(kind=kind,**fields)),
                        clock=lambda:clock[0])
    rid=track['name'];text=track['text']
    scheduler.text(rid,text)
    scheduler.alignment(rid,dict(version=1,anchors=anchors))
    scheduler.playback(rid,0.)
    rejected=[]
    for row in rows:
        try:
            plan,source=bind_keyframes(catalog,row,Chunk(text,0,text))
            scheduler.add(rid,plan,source)
        except ValueError as error:
            rejected.append(dict(action=row.get('action'),reason=str(error)))
    for step in range(int(track['duration_s']*100)+1):
        clock[0]=step/100
        if scheduler.active and clock[0]>=scheduler.active['busy_until']:
            scheduler.execution_result(scheduler.active['job'].id,True,reason='virtual_only')
        scheduler.tick()
    commands=[]
    for event in events:
        if event['kind']!='gesture.command':continue
        if event['end_monotonic']>track['duration_s']:
            rejected.append(dict(action=event['action'],reason='beyond_audio_end'))
            continue
        commands.append(dict(action=event['action'],start_s=event['start_monotonic'],
            arrival_s=event['arrival_monotonic'],end_s=event['end_monotonic'],
            core_s=event['core_s'],hold_s=event['hold_s'],frame_durations_s=event.get('frame_durations_s')))
    return dict(version=1,source=track['source'],catalog=catalog_signature(catalog),
        original_text=text,source_session=str(directory),duration_s=track['duration_s'],
        generation='offline_inference_virtual_schedule',physical_execution_verified=False,
        inference=inference,commands=commands,candidates=rows,anchors=anchors,
        skipped=rejected+[e for e in events if e['kind']=='gesture.skipped'],
        prepared=prepared_timeline(commands,catalog))


def prepare_tracks(ready, catalog):
    """Explicit API/GPU preparation, with no ROS, speaker, microphone or motion."""
    import threading
    import time
    from dotenv import load_dotenv
    from GuideBot.conversation.alignment.timestamps import StreamingTimestamps
    from GuideBot.actions.timing import BACKEND_OPTIONS
    from GuideBot.actions.semantic_planner import SemanticPlanner
    config=Path(os.environ.get('GUIDEBOT_CONFIG_FILE',
        Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'guidebot/conversation.env'))
    load_dotenv(config,override=False,interpolate=False)
    if not os.environ.get('DEEPSEEK_API_KEY'):
        raise ValueError('DEEPSEEK_API_KEY is not set in '+str(config))
    directory=Path(tempfile.mkdtemp(prefix='prepare-',dir=str(ready[0][1].parent)))
    final=threading.Event(); snapshots={}; failures=[]; events=[]
    def receive(kind,**fields):
        events.append(dict(kind=kind,**fields))
        if kind=='alignment.starts':snapshots[fields['response_id']]=fields['anchors']
        if kind=='alignment.error':failures.append(fields.get('message',kind));final.set()
        if kind=='alignment.final':final.set()
    worker=StreamingTimestamps(directory,receive,
        alignment_options=dict(window=300.,step=.5,tail=.1,resync_every=0.,
                               final_repair=True,punctuation_window=False),
        backend_options=dict(BACKEND_OPTIONS))
    planner=None
    try:
        print('离线准备：加载GPU时间戳模型；不启动扬声器或机器人。',flush=True)
        worker.start(timeout=90)
        planner=SemanticPlanner(catalog,provider='deepseek')
        from GuideBot.actions.catalog import units_for
        for track,path,existing in ready:
            if existing is not None:
                print(track['name']+'缓存已就绪，跳过API。',flush=True);continue
            final.clear();rid=track['name']
            worker.send('text',rid,track['text']);worker.send('audio',rid,track['pcm']);worker.send('done',rid)
            if not final.wait(120) or failures:raise RuntimeError('Offline alignment failed; '+str(directory))
            anchors=snapshots.get(rid,[])
            if len(anchors)!=len(units_for(track['text'])):raise ValueError('Offline alignment incomplete')
            print(rid+'：调用DeepSeek生成动作。',flush=True)
            began=time.monotonic(); result=planner.analyze(track['text'])
            save_cache(directory/(rid+'-model.json'),result)
            rows=result['actions']
            value=plan_offline(track,anchors,rows,catalog,directory,
                dict(provider='deepseek',model=planner.model,elapsed_s=time.monotonic()-began))
            save_cache(path,value)
            print('{}：已缓存 {} 个动作，{}。'.format(rid,len(value['commands']),path),flush=True)
    finally:
        worker.close()
        if planner:planner.close()
        save_cache(directory/'alignment-events.json',events)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audio-directory', type=Path, default=ROOT/'assets/audio')
    parser.add_argument('--cache-directory', type=Path, default=DEFAULT_CACHE)
    parser.add_argument('--prepare-only',action='store_true',help='Generate API/GPU caches without audio or robot')
    parser.add_argument('--refresh', action='store_true', help='Explicitly regenerate selected caches via API')
    parser.add_argument('--only', choices=['audio1','audio2'])
    parser.add_argument('--gesture-backend', choices=['unitree','simulated'], default='unitree')
    parser.add_argument('--dry-run', action='store_true', help='Check pairs/cache; no Enter, API, GPU or hardware')
    args = parser.parse_args(argv)
    from GuideBot.actions.catalog import Catalog
    from test.experiments.gesture.play_recorded_stream import run
    catalog = Catalog()
    tracks = [load_track(args.audio_directory.expanduser().resolve(), n)
              for n in ([args.only] if args.only else ['audio1','audio2'])]
    # Validate both files and caches before the first hardware authorization.
    ready = [(t, args.cache_directory.expanduser()/(t['name']+'.json')) for t in tracks]
    ready = [(t, p, None if args.refresh else read_cache(p,t,catalog)) for t,p in ready]
    if args.prepare_only and not args.dry_run:
        args.cache_directory.expanduser().mkdir(parents=True,exist_ok=True,mode=0o700)
        prepare_tracks(ready,catalog)
        return 0
    if not args.dry_run and all(cache is not None for _,_,cache in ready):
        cached_prepared={track['name']:cache['prepared'] for track,_,cache in ready}
        packets=[];previous=None
        for track,path,cache in ready:
            print('{}: {:.2f}s | {}个缓存动作 | 零API'.format(
                track['name'],track['duration_s'],len(cache['commands'])),flush=True)
            if previous is not None:
                packets.append(dict(kind='operator_enter',response_id=track['name'],
                                    previous_response_id=previous,at=0.))
            packets.extend(packets_for(track,True));previous=track['name']
        print('只初始化一次设备，两段共用同一会话；显示已就绪后按Enter播放。',flush=True)
        options=SimpleNamespace(fixture=args.audio_directory.resolve(),round=None,
            gesture_backend=args.gesture_backend,prepared=next(iter(cached_prepared.values())),
            cached_prepared=cached_prepared,warm_before_enter=True,
            provenance=dict(fixture=None,audio_source='local_mp3_resampled_16k',
                sources=[dict(audio=t['audio'],cache=str(p)) for t,p,_ in ready],
                shared_devices=True))
        run(options,packets,set(cached_prepared))
        return 0
    for index,(track,path,cache) in enumerate(ready,1):
        print('{}: {:.2f}s | {} | 缓存 {}'.format(track['name'],track['duration_s'],
              '缓存播放：零API、无需GPU时间戳' if cache else '首次实时规划：DeepSeek API＋GPU时间戳',path), flush=True)
        if args.dry_run:
            continue
        print(('正在准备设备，显示已就绪后按 Enter 立即播放 ' if cache else '下一次 Enter 播放 ')+
              track['name']+'；Ctrl+C 退出。',flush=True)
        options = SimpleNamespace(fixture=args.audio_directory.resolve(), round=index,
                                  gesture_backend=args.gesture_backend,
                                  prepared=cache['prepared'] if cache else None,
                                  warm_before_enter=cache is not None,
                                  local_alignment=track if cache is None else None,
                                  provenance=dict(fixture=None, audio_source='local_mp3_resampled_16k',
                                      source_audio=track['audio'],
                                      source_text=str(Path(track['audio']).with_suffix('.md'))))
        directory = run(options, packets_for(track, cached=cache is not None), {track['name']})
        if cache is None:
            try:
                cache = cache_from_session(directory,track,catalog)
                save_cache(path,cache)
            except (ValueError, OSError) as error:
                print('本段播放完成，但未保存动作缓存：{}。日志：{}'.format(error,directory),flush=True)
                print('继续下一段；本段下次运行仍需实时规划。',flush=True)
                continue
            print('已保存 {} 个成功执行的动作：{}'.format(len(cache['commands']),path),flush=True)
    return 0


if __name__=='__main__':
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, EOFError):
        raise SystemExit(130)
    except (OSError, ValueError, RuntimeError) as error:
        print('错误：'+str(error),file=sys.stderr)
        raise SystemExit(1)

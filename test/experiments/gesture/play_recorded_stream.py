"""Enter-triggered recorded StepFun arrivals -> live alignment/planner/robot.

Never opens a microphone or calls StepFun. --dry-run opens no runtime/device/API.
"""
import argparse
import collections
import json
import os
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from test.experiments.gesture.replay_session import DEFAULT_OUTPUT, stream_inputs


class RecordedResources:
    """Lifecycle endpoint for this Enter-authorized, microphone-free host.

    ROS remains the session authority; this endpoint reports the manually
    prepared replay resources rather than creating a conversation VoiceWorker.
    The existing host transport still owns execution and heartbeat handling.
    """
    def __init__(self, root, session_id, stopping):
        from runtime.ipc.channel import Server
        self.path=Path(root)/'resources.sock'
        self.session_id=session_id
        self.stopping=stopping
        self.active=False
        self.server=Server(self.path,self.rpc)

    def rpc(self, request):
        if (request.get('session_id'),request.get('generation')) != (self.session_id,1):
            raise ValueError('Recorded resource session fence rejected')
        op=request.get('op')
        if op=='activate':
            if self.stopping.is_set():raise RuntimeError('Recorded resources already stopped')
            self.active=True
            return True
        if op=='deactivate':
            self.active=False
            self.stopping.set()
            return True
        if op=='health':
            return dict(active=self.active,failed=self.stopping.is_set())
        if op=='heartbeat':return True
        raise ValueError('Unknown recorded resource operation')

    def close(self):
        self.active=False
        self.server.close()
        self.path.unlink(missing_ok=True)


def recorded_packets(directory, round_number=None):
    manifest=json.loads((directory/'fixture.json').read_text())
    responses=manifest['responses']
    if round_number is not None:
        if not 1 <= round_number <= len(responses):
            raise ValueError('Round must be between 1 and '+str(len(responses)))
        responses=[responses[round_number-1]]
    selected={r['response_id'] for r in responses}
    # Fully validate sample hashes/packet boundaries BEFORE Enter or resources.
    packets=[e for e in stream_inputs(directory) if e['response_id'] in selected
             and e['kind'] in {'text_delta','text','done','audio'}]
    if not packets or not any(e['kind']=='audio' for e in packets):
        raise ValueError('No recorded audio selected')
    origin=packets[0]['at']
    for e in packets:e['at']-=origin
    return packets, selected


def deliver(event, gestures, timestamps, speaker):
    """Ignore historical plans/playback/anchors: use today's actual callbacks."""
    kind=event['kind'];rid=event['response_id']
    if kind in {'text_delta','text'}:
        gestures.submit(kind,rid,text=event['text'])
        timestamps.send(kind,rid,event['text'])
    elif kind=='audio':
        timestamps.send('audio',rid,event['pcm'])
        speaker.feed_pcm16(rid,event['pcm'])
    elif kind=='done':
        gestures.submit('done',rid)


def run(args, packets, selected):
    prepared = getattr(args, 'prepared', None)
    local_alignment = getattr(args, 'local_alignment', None) if prepared is None else None
    if prepared is None:
        from dotenv import load_dotenv
        config=Path(os.environ.get('GUIDEBOT_CONFIG_FILE',
            Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'guidebot/conversation.env'))
        load_dotenv(config,override=False,interpolate=False)
        if not os.environ.get('DEEPSEEK_API_KEY'):
            raise RuntimeError('DEEPSEEK_API_KEY is not set in '+str(config))
        os.environ['GUIDEBOT_PLANNER_PROVIDER']='deepseek'
    from runtime.app.local_runtime import LocalRuntime
    from runtime.app.workers.motion import MotionRuntime
    from runtime.ipc.transport import ROSGestureService
    from GuideBot.gesture.catalog import Catalog
    from GuideBot.gesture.timing import ALIGNMENT_OPTIONS,BACKEND_OPTIONS
    from GuideBot.conversation.alignment.timestamps import StreamingTimestamps
    from GuideBot.conversation.playback import StreamingSpeaker
    warm = getattr(args, 'warm_before_enter', False)
    cached_prepared=getattr(args,'cached_prepared',None)
    if cached_prepared is None and prepared is not None:
        cached_prepared={next(iter(selected)):prepared}
    if warm and (prepared is None or set(cached_prepared or {}) != selected):
        raise ValueError('Warm standby requires a cached plan for every selected response')
    # Legacy live replay gates all initialization. Cached standby prepares
    # devices first, holds the current pose, and gates every PCM/gesture on Enter.
    if not warm:
        input('将播放机器人扬声器'+('并执行真机手势' if args.gesture_backend=='unitree' else '，动作仅模拟')+
              '；不采集麦克风。按 Enter 开始，Ctrl+C 取消：')
    runtime=LocalRuntime(**({'prepared_only': True} if prepared is not None else {}))
    directory=runtime.root/'session'
    stop=threading.Event();lock=threading.RLock();drained=set();errors=[];counts=collections.Counter()
    motion=gestures=timestamps=speaker=resources=None
    phase='standby';status='starting'
    prepared_loaded=set()
    aligned=threading.Event(); prepared_ready=threading.Event(); full_alignment={}; latest_alignment={}
    log=(directory/'recorded-playback.jsonl').open('w',encoding='utf-8')
    def record(kind,**fields):
        with lock:
            log.write(json.dumps(dict(kind=kind,monotonic=time.monotonic(),**fields),ensure_ascii=False,default=str)+'\n');log.flush()
            counts[kind]+=1
        if kind.startswith('startup.'):
            print('[启动]',fields.get('phase',''),kind.rsplit('.',1)[-1],
                  str(round(fields.get('elapsed_s',0),1))+'s',fields.get('message',''),flush=True)
        if kind in {'gesture.command','gesture.skipped','gesture.planner_started','gesture.planner_result',
                    'playback.started','playback.drained_estimated','alignment.ready','alignment.error'}:
            print(kind, fields.get('action',''),fields.get('reason',''),fields.get('alignment_mode',''),flush=True)
    def startup(name, callback, message=''):
        nonlocal phase
        phase=name
        began=time.monotonic();finished=threading.Event()
        record('startup.phase.started',phase=name,message=message,elapsed_s=0)
        def progress():
            while not finished.wait(2):
                record('startup.phase.waiting',phase=name,elapsed_s=time.monotonic()-began)
        reporter=threading.Thread(target=progress,daemon=True,name='replay-startup-progress')
        reporter.start()
        try:
            value=callback()
            record('startup.phase.ready',phase=name,elapsed_s=time.monotonic()-began)
            return value
        except BaseException as error:
            record('startup.phase.failed',phase=name,elapsed_s=time.monotonic()-began,error=type(error).__name__)
            raise
        finally:
            finished.set();reporter.join(timeout=1)

    def fail(error):
        with lock:errors.append(type(error).__name__+': '+str(error))
        stop.set()
    def gesture_event(kind,**fields):
        record(kind,**fields)
        if kind=='gesture.prepared' and fields.get('response_id') in selected:
            prepared_loaded.add(fields['response_id'])
            if prepared_loaded==selected:prepared_ready.set()
        if warm and kind=='gesture.rejected':fail(RuntimeError(fields.get('reason',kind)))
        if kind in {'gesture.transport_lost','gesture.error'}:fail(RuntimeError(fields.get('reason',kind)))
    def alignment_event(kind,**fields):
        record(kind,**fields)
        if kind=='alignment.starts':
            latest_alignment.update(version=fields['version'],anchors=fields['anchors'])
            if gestures and local_alignment is None:
                gestures.submit('alignment',fields['response_id'],version=fields['version'],anchors=fields['anchors'])
        if kind=='alignment.final' and local_alignment is not None:
            full_alignment.update(latest_alignment)
            aligned.set()
        if kind=='alignment.error':fail(RuntimeError(fields.get('message',kind)))
    def speaker_event(kind,**fields):
        record(kind,**fields)
        rid=fields.get('response_id')
        if kind=='playback.started':
            gestures.submit('playback',rid,origin=time.monotonic())
        elif kind=='playback.drained_estimated':
            gestures.submit('cancel',rid,reason='recorded_playback_drained')
            with lock:drained.add(rid)
    try:
        print('实机回放日志：'+str(directory),flush=True)
        startup('ros',runtime.start,'启动ROS待机图')
        if prepared is None:
            options=dict(ALIGNMENT_OPTIONS)
            if local_alignment is not None:
                options.update(window=300.,punctuation_window=False,final_repair=True)
            timestamps=StreamingTimestamps(directory,alignment_event,
                alignment_options=options,backend_options=dict(BACKEND_OPTIONS))
            startup('alignment',timestamps.start,'加载并预热GPU时间戳模型；完成后才启动扬声器。日志：'+str(directory/'alignment-worker.log'))
        if local_alignment is not None:
            def align_local():
                from GuideBot.gesture.catalog import units_for
                rid=local_alignment['name']
                timestamps.send('text',rid,local_alignment['text'])
                timestamps.send('audio',rid,local_alignment['pcm'])
                timestamps.send('done',rid)
                deadline=time.monotonic()+120
                while not aligned.wait(.05):
                    if stop.is_set():raise RuntimeError('Local alignment failed')
                    if time.monotonic()>deadline:raise TimeoutError('Local alignment timed out')
                if len(full_alignment.get('anchors',[])) != len(units_for(local_alignment['text'])):
                    raise ValueError('Local alignment incomplete; inspect alignment log')
            startup('local_alignment',align_local,'播放前对本地完整录音打时间戳；API仍在播放时实时调用')
        if args.gesture_backend=='unitree':
            motion=MotionRuntime();motion.log_directory=directory
            startup('motion',motion.start,'启动原生动作服务并接管上肢')
        gestures=ROSGestureService(directory,gesture_event,catalog=Catalog(),root=runtime.root/'ipc',
            execution_mode='robot' if args.gesture_backend=='unitree' else 'simulation')
        resources=RecordedResources(runtime.root/'ipc',gestures.session_id,stop)
        startup('planner',gestures.start,'连接ROS动作规划服务')
        speaker=StreamingSpeaker(stop,fail,chunk_ms=200,gain=1,on_event=speaker_event)
        if not startup('speaker',speaker.start,'初始化G1扬声器'):raise RuntimeError('Speaker failed to initialize')
        if warm:
            for rid,segment in cached_prepared.items():
                gestures.submit('prepared',rid,text=json.dumps(segment,ensure_ascii=False))
            rid=packets[0]['response_id']
            deadline=time.monotonic()+10
            while not prepared_ready.wait(.05):
                if stop.is_set() or gestures.failed.is_set():raise RuntimeError('Cached standby failed')
                if time.monotonic()>deadline:raise TimeoutError('Cached plan did not become ready')
            phase='standby';status='ready'
            record('startup.standby.ready',phase=phase,message='设备和缓存均已就绪；尚未播放或执行讲稿动作',elapsed_s=0)
            input('已就绪。按 Enter 立即播放 '+rid+'，Ctrl+C 退出：')
            if stop.is_set() or gestures.failed.is_set():raise RuntimeError('Cached standby stopped')
        phase='replay';status='playing'
        record('startup.replay.ready',phase=phase,message='开始按原始到达节奏回放文本和音频',elapsed_s=0)
        # Finish PCM only after its final recorded packet, regardless of transcript.done ordering.
        final_audio={e['response_id']:i for i,e in enumerate(packets) if e['kind']=='audio'}
        write_provenance=dict(fixture=str(args.fixture/'fixture.json'),round=args.round,
            stepfun_requests=0,planner='deepseek' if prepared is None else 'prepared-only/no-api',
            alignment='live_gpu_punctuation' if prepared is None else 'cached_timeline',
            gesture_backend=args.gesture_backend,audio_source='processed_16k_speaker_reference',
            historical_plans_used=prepared is not None,historical_alignment_used=prepared is not None)
        if local_alignment is not None:
            write_provenance['alignment']='precomputed_local_full_audio'
        write_provenance.update(getattr(args,'provenance',{}))
        (directory/'recorded-provenance.json').write_text(json.dumps(write_provenance,indent=2))
        audio_done=set();text_done=set();alignment_done=set()
        origin=time.monotonic()
        for i,event in enumerate(packets):
            if event['kind']=='operator_enter':
                deadline=time.monotonic()+15
                while event['previous_response_id'] not in drained:
                    if stop.is_set() or gestures.failed.is_set():raise RuntimeError('Cached playback stopped')
                    if time.monotonic()>deadline:raise TimeoutError('Previous audio did not drain')
                    stop.wait(.02)
                phase='standby';status='ready'
                input('已就绪。无需重新初始化，按 Enter 播放 '+event['response_id']+'，Ctrl+C 退出：')
                if stop.is_set() or gestures.failed.is_set():raise RuntimeError('Cached standby stopped')
                origin=time.monotonic();phase='replay';status='playing'
                continue
            while not stop.is_set() and time.monotonic()-origin<event['at']:
                stop.wait(min(.02,event['at']-(time.monotonic()-origin)))
            if stop.is_set() or gestures.failed.is_set():raise RuntimeError('Replay stopped: '+str(errors))
            record('recorded.arrival',source_kind=event['kind'],**{k:v for k,v in event.items() if k not in {'pcm','kind'}})
            if prepared is not None:
                if event['kind']=='prepared' and not warm:
                    gestures.submit('prepared',event['response_id'],text=json.dumps(prepared,ensure_ascii=False))
                elif event['kind']=='audio':
                    speaker.feed_pcm16(event['response_id'],event['pcm'])
            elif local_alignment is not None:
                if event['kind'] in {'text','text_delta'}:
                    gestures.submit(event['kind'],event['response_id'],text=event['text'])
                    gestures.submit('alignment',event['response_id'],**full_alignment)
                elif event['kind']=='done':
                    gestures.submit('done',event['response_id'])
                elif event['kind']=='audio':
                    speaker.feed_pcm16(event['response_id'],event['pcm'])
            else:
                deliver(event,gestures,timestamps,speaker)
            rid=event['response_id']
            if event['kind']=='audio' and final_audio[rid]==i:
                speaker.finish(rid);audio_done.add(rid)
            if event['kind']=='done':text_done.add(rid)
            if timestamps and local_alignment is None and rid in audio_done and rid in text_done and rid not in alignment_done:
                timestamps.send('done',rid);alignment_done.add(rid)
        until=time.monotonic()+max(sum(len(e['pcm']) for e in packets if e['kind']=='audio')/32000,0)+15
        while not stop.is_set():
            with lock:
                if drained==selected:break
            if time.monotonic()>until:raise TimeoutError('Speaker did not drain')
            stop.wait(.05)
        if errors:raise RuntimeError(str(errors))
        status='completed'
    except KeyboardInterrupt:
        status='interrupted'
        record('replay.interrupted',phase=phase)
        raise
    except BaseException as error:
        status='failed'
        errors.append(type(error).__name__+': '+str(error))
        record('replay.failed',phase=phase,error=type(error).__name__)
        raise
    finally:
        # Stop audio before releasing motion ownership, including Ctrl+C/errors.
        for resource,method in ((speaker,'close'),(timestamps,'close'),(gestures,'close'),(resources,'close'),
                                (motion,'stop'),(runtime,'stop')):
            if resource is not None:
                try:
                    getattr(resource,method)()
                except Exception as error:
                    errors.append(type(error).__name__+': '+str(error))
                    status='failed'
        with lock:
            (directory/'recorded-result.json').write_text(json.dumps(dict(status=status,phase=phase,counts=counts,errors=errors,
                drained=sorted(drained),stepfun_requests=0),ensure_ascii=False,indent=2))
            log.close()
        print('回放'+{'completed':'完成','interrupted':'已中断','failed':'失败'}.get(status,status)+'，阶段：'+phase+'，日志：'+str(directory),flush=True)

    return directory


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--fixture',type=Path,default=DEFAULT_OUTPUT)
    p.add_argument('--round',type=int,help='1-based reply number; default replays all replies')
    p.add_argument('--gesture-backend',choices=['simulated','unitree'],default='simulated')
    p.add_argument('--dry-run',action='store_true',help='Validate recordings only; no sound, ROS, GPU, cloud or robot')
    args=p.parse_args();args.fixture=args.fixture.expanduser().resolve()
    packets,selected=recorded_packets(args.fixture,args.round)
    if args.dry_run:
        print(json.dumps(dict(responses=len(selected),text_deltas=sum(e['kind']=='text_delta' for e in packets),
            audio_packets=sum(e['kind']=='audio' for e in packets),duration_s=packets[-1]['at'],
            fixture=str(args.fixture),hardware=False,api=False),ensure_ascii=False,indent=2));return
    run(args,packets,selected)


if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:raise SystemExit(130)

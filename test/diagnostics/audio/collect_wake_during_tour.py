#!/usr/bin/env python3
"""Play point_1 without interruption and record Enter-marked wake attempts, optional live wake detection, no cloud."""
import argparse
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import select
import sys
import threading
import time
import uuid
import wave

REPO=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(REPO))
from test.diagnostics.audio.collect_questions import Recorder, Cancelled, enter
from GuideBot.conversation.playback import StreamingSpeaker


class WakeRecorder(Recorder):
    def __init__(self,directory,**kwargs):
        super().__init__(directory,dict(prompt_path='GuideBot/task/guide/providers/qwen/prompt.md',questions=[]),[],**kwargs)
        self.packet_observer=None
        source=self.source
        def observed_source(*args,**kwargs):
            for seq,block,received in source(*args,**kwargs):
                if self.packet_observer is not None:self.packet_observer(seq,block,received)
                yield seq,block,received
        self.source=observed_source
        self.markers=[]
        self.metadata.update(experiment='point1-uninterrupted-wake-corpus',playback=True,
            processing='none',wake_detection=False,cloud=False,wake_markers=self.markers,
            marker_semantics='Enter means about to speak a short wake word; no end marker',
            reference_note='Speaker reference is SDK-submitted audio, not an acoustic loopback. Playback times are estimates.')
        self.metadata.pop('distance_note',None);self.metadata.pop('planned_distances_m',None)
        self.checkpoint()

    def mark(self,at,playhead_s):
        with self.lock:
            row=dict(id=len(self.markers)+1,marked_elapsed=at-self.started,
                     capture_sample_offset=self.samples,estimated_playhead_s=playhead_s)
            self.markers.append(row)
            self.event('wake.mark',at,marker_id=row['id'],estimated_playhead_s=playhead_s,
                       capture_sample_offset=self.samples)
            self.checkpoint()
            return row

    def export_clips(self):
        pass  # No end labels: keep the full continuous waveform, never invent boundaries.


class Trial:
    def __init__(self,recorder,*,gain=1.5,speaker_factory=StreamingSpeaker):
        self.recorder=recorder;self.drained=threading.Event();self.failed=threading.Event()
        self.monitor=None
        self.error=None;self.reference_samples=0;self.reference=None;self.reference_index=None
        self.speaker=speaker_factory(threading.Event(),self.fail,200,gain,
                                     self.playback_event,self.reference_audio)
        self.producer=None;self.reference_lock=threading.Lock();self.rid='point_1-full'

    def fail(self,error):
        self.error=type(error).__name__+': '+str(error)
        self.failed.set()

    def playback_event(self,kind,**fields):
        self.recorder.event(kind,**fields)
        if kind=='playback.drained_estimated' and fields.get('response_id')==self.rid:
            self.drained.set()

    def reference_audio(self,pcm,at,**fields):
        if self.monitor is not None:self.monitor.reference(pcm,at,**fields)
        with self.reference_lock:
            self.reference.writeframes(pcm)
            row=dict(submitted_elapsed=at-self.recorder.started,
                     sample_offset=self.reference_samples,samples=len(pcm)//2,**fields)
            if row.get('rpc_finished') is not None:
                row['rpc_finished_elapsed']=row.pop('rpc_finished')-self.recorder.started
            self.reference_index.write(json.dumps(row)+'\n');self.reference_index.flush()
            self.reference_samples+=len(pcm)//2

    def start(self,pcm):
        self.reference=wave.open(str(self.recorder.directory/'speaker-reference-16k.wav'),'wb')
        self.reference.setparams((1,2,16000,0,'NONE',''))
        self.reference_index=(self.recorder.directory/'speaker-reference-index.jsonl').open('w')
        if not self.speaker.start():raise RuntimeError(self.error or 'Speaker startup failed')
        def produce():
            try:
                for offset in range(0,len(pcm),48000):
                    if self.speaker.stopping.is_set():return
                    self.speaker.feed(self.rid,pcm[offset:offset+48000])
                self.speaker.finish(self.rid)
            except Exception as error:self.fail(error)
        self.producer=threading.Thread(target=produce,name='point1-producer',daemon=True)
        self.producer.start()

    def check(self):
        self.recorder.check()
        if self.failed.is_set():raise RuntimeError(self.error)

    def completed(self):
        return self.drained.is_set() and not self.speaker.is_playing()

    def mark(self,at):
        return self.recorder.mark(at,self.speaker.estimated_played_seconds(self.rid))

    def close(self):
        try:
            self.speaker.close()
            if self.producer:
                self.producer.join(timeout=5)
                if self.producer.is_alive():raise RuntimeError('Narration producer did not stop')
        finally:
            if self.monitor is not None:
                self.recorder.stopping.set()
                if self.recorder.thread.ident is not None:
                    self.recorder.thread.join(timeout=20)
                    if self.recorder.thread.is_alive():raise RuntimeError('采集线程未停止，保留诊断文件')
                self.monitor.close()
            if self.reference:self.reference.close()
            if self.reference_index:self.reference_index.close()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--detect-wake',action='store_true',help='Live LocalVQE14 delay=0 + SeACo; only print hits, do not interrupt')
    parser.add_argument('--quiet-run', action='store_true', help='Record a full playback baseline without spoken wake attempts')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--control',help='M260C control serial path')
    parser.add_argument('--data',help='M260C raw audio serial path')
    parser.add_argument('--gain',type=float,default=float(os.getenv('G1_SPEAKER_GAIN','1.5')))
    args=parser.parse_args(argv)
    if not 0<args.gain<=4:parser.error('--gain must be >0 and <=4')
    source=REPO/'assets/audio/guide_point1_sandbox/audio.wav';data=source.read_bytes()
    with wave.open(io.BytesIO(data)) as stream:
        if (stream.getnchannels(),stream.getsampwidth(),stream.getframerate(),stream.getcomptype())!=(1,2,24000,'NONE'):
            raise ValueError('point_1 must be mono PCM16 24k WAV')
        pcm=stream.readframes(stream.getnframes());duration=stream.getnframes()/24000
    words=[x.strip() for x in (REPO/'GuideBot/conversation/config/frontend/wake_words.txt').read_text().splitlines()
           if x.strip() and not x.lstrip().startswith('#')]
    if args.detect_wake:
        from GuideBot.task.guide.doubao import TourQuestionSession
        words = list(TourQuestionSession.interrupt_wake_words)
    print('完整播放point_1，约{:.2f}秒；{}，不打断讲稿。'.format(duration,
          '实时LocalVQE v1.4 → SeACo（仅打印检测）' if args.detect_wake else '仅录音，不启用识别'),flush=True)
    if args.quiet_run:
        print('请全程保持安静，等讲稿自动播完。', flush=True)
    else:
        print('播放中每按一次Enter，表示即将说唤醒词（{}）；无需标结束。'.format(' / '.join(words)),flush=True)
    try:enter('按Enter授权录音并开始播放；Ctrl+C取消：')
    except (Cancelled,KeyboardInterrupt):return 0
    directory=args.output or Path(os.getenv('XDG_STATE_HOME',str(Path.home()/'.local/state')))/'guidebot/experiments'/(
        'wake-point1-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    recorder=WakeRecorder(directory,control=args.control,data=args.data)
    recorder.metadata.update(narration_sha256=hashlib.sha256(data).hexdigest(),narration_duration_s=duration,
                             wake_words=words,speaker_gain=args.gain,speaker_volume=100,
                             quiet_run=args.quiet_run)
    (directory/'narration-source-24k.wav').write_bytes(data)
    trial=Trial(recorder,gain=args.gain);reason='error';status=1
    try:
        if args.detect_wake:
            from test.diagnostics.audio.live_wake_monitor import LiveWakeMonitor
            print('正在加载实时唤醒模型……',flush=True)
            trial.monitor=LiveWakeMonitor(recorder,trial.fail)
            recorder.packet_observer=trial.monitor.offer
            recorder.metadata.update(wake_detection=True,
                wake_detection_processing='LocalVQEEcho14 200K threads1 delay0 -> SeACo 2s/1s; no AGC/additional DN')
            recorder.checkpoint()
            trial.monitor.start()
        recorder.start();trial.start(pcm)
        print('播放及录音已启动。' + ('请保持安静。' if args.quiet_run else '空Enter后说一次唤醒词。')
              + '输入 stop 可提前结束。', flush=True)
        while not trial.completed():
            trial.check()
            ready,_,_=select.select([sys.stdin],[],[],.05)
            if not ready:continue
            line=sys.stdin.readline();at=time.monotonic()
            if not line or line.strip().lower()=='stop':
                reason='operator_stop' if line else 'stdin_closed';status=0;break
            if line.strip():
                print('仅空Enter标记；stop结束。',flush=True);continue
            if args.quiet_run:
                continue
            if trial.completed():
                reason='complete';status=0;break
            row=trial.mark(at)
            print('[标记{}] 请说唤醒词（播放约{:.2f}秒）；无需结束键。'.format(row['id'],row['estimated_playhead_s']),flush=True)
        else:
            reason='complete';status=0
            print('讲稿播放结束，实验自动结束。',flush=True)
    except KeyboardInterrupt:
        reason='keyboard_interrupt';status=0
    except Exception as error:
        recorder.event('experiment.error',message=str(error),error_type=type(error).__name__)
        print('实验异常：'+str(error),file=sys.stderr)
    finally:
        try:trial.close()
        except Exception as error:
            recorder.error=recorder.error or str(error);reason='cleanup_error';status=1
        finally:
            recorder.metadata.update(speaker_reference_samples=trial.reference_samples,stop_reason=reason)
            if trial.failed.is_set():
                recorder.error=recorder.error or trial.error;reason='detection_error';status=1
            recorder.finish(reason)
            print('实验录音已保存：'+str(directory),flush=True)
    return status


if __name__=='__main__':sys.exit(main())

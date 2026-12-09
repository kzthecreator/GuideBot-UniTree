#!/usr/bin/env python3
"""静息唤醒实测：Enter只标记；仅ASR完整识别小波小波才确认，持续测试直到stop。"""
import argparse
from datetime import datetime
import os
from pathlib import Path
import select
import sys
import time
import uuid
import wave

_repo = next(p for p in Path(__file__).resolve().parents
             if (p/'main.py').is_file() and (p/'GuideBot').is_dir())
sys.path.insert(0,str(_repo))
from test.diagnostics.audio.collect_questions import Recorder
from GuideBot.task.guide.registration import atomic_json

KEYWORD = '小波小波'


def strict_wake(options):
    from GuideBot.conversation.m260c import WakeWord
    wake = WakeWord(dict(options,wake_words=[KEYWORD]))
    # Keep the same ASR hotwords as the formal single-小波 configuration;
    # change only the acceptance keyword, not the acoustic recognition hints.
    wake.detector.hotwords = '小波 小波小波'
    return wake


class IdleMonitor:
    def __init__(self, recorder, options):
        from GuideBot.conversation.processing.frontend import Frontend
        from GuideBot.conversation.processing.capture_worker import CaptureWorker
        self.recorder=recorder; self.hits=0; self.expected=0; self.tracks={}
        self.wake=strict_wake(options)
        self.wake.detector.trace=recorder.event
        try:
            self.frontend=Frontend(dict(options,listen_agc=False,listen_denoise=False),tour=False,
                wake=self.wake,trace=recorder.event,record=self.record)
        except BaseException:
            self.wake.close(); raise
        self.frontend.set_mode('wake')
        self.worker=CaptureWorker(self.process,self.fail,recorder.stats)
        source=recorder.source
        def observed(*args,**kwargs):
            for seq,block,received in source(*args,**kwargs):
                self.worker.offer(seq,block,received)
                yield seq,block,received
        recorder.source=observed

    def fail(self,error):
        self.recorder.error=str(error)
        self.recorder.event('wake.error',message=str(error))
        self.recorder.stopping.set()

    def record(self,name,pcm):
        if name not in self.tracks:
            target=wave.open(str(self.recorder.directory/(name+'-16k.wav')),'wb')
            target.setparams((1,2,16000,0,'NONE','')); self.tracks[name]=target
        self.tracks[name].writeframes(pcm)

    def publish(self, final_flush=False):
        for left,right in self.wake.detector.last_hits_ms:
            self.hits+=1
            self.recorder.event('wake.confirmed',confirmation_id=self.hits,keyword=KEYWORD,
                asr_audio_start_s=left/1000,asr_audio_end_s=right/1000,final_flush=final_flush)
            print('[确认{}][+{:.3f}s] ASR完整识别到“小波小波”。'.format(
                self.hits,time.monotonic()-self.recorder.started),flush=True)

    def process(self,seq,block,received,context=None):
        from GuideBot.robot.audio.m260c.array import mix_microphones
        from GuideBot.robot.audio.m260c.capture import CAPTURE_FRAMES
        gap=max(0,seq-self.expected)*CAPTURE_FRAMES
        if seq!=self.expected:
            self.recorder.event('wake.capture_gap',expected_seq=self.expected,actual_seq=seq,missing_samples=gap)
            if seq<self.expected:
                self.frontend.set_mode('off');self.frontend.set_mode('wake')
        self.expected=seq+1
        for frame in self.frontend.process(mix_microphones(block).tobytes(),received,gap_samples=gap):
            frame.capture_seq=seq;frame.capture_received_at=received
            if self.frontend.detect(frame):self.publish()

    def close(self):
        self.worker.close()
        try:
            self.wake.detector.flush();self.publish(final_flush=True)
            self.recorder.metadata['wake_result']=dict(confirmations=self.hits,
                skipped_windows=self.wake.detector.skipped_windows,
                inference_ms=list(self.wake.detector.completed_ms),frontend=dict(self.frontend.stats))
        finally:
            self.frontend.close()
            for track in self.tracks.values():track.close()


def mark_attempt(recorder,index):
    recorder.event('wake.mark',mark_id=index,keyword=KEYWORD,meaning='即将说唤醒词；仅记录，不触发识别或确认')
    print('[标记{}] 请说“小波小波”。'.format(index),flush=True)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--control',help='M260C控制串口；默认自动识别')
    parser.add_argument('--data',help='M260C数据串口；默认自动识别')
    parser.add_argument('--output',type=Path,help='新建实验目录，不覆盖已有数据')
    args=parser.parse_args(argv)
    print('原始采音→正式静息DPDFNet降噪→SeACo ASR（2秒窗、1秒步进；无VAD门控）。',flush=True)
    print('不播放、不连接云端；单独“小波”不确认；Enter只标记，stop结束保存。',flush=True)
    try:
        if input('按Enter授权加载模型并开始录音；Ctrl+C取消：').strip():return 0
    except (EOFError,KeyboardInterrupt):return 0
    directory=(args.output or Path(os.getenv('XDG_STATE_HOME',str(Path.home()/'.local/state')))/'guidebot/experiments'/(
        'idle-wake-double-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])).expanduser().resolve()
    recorder=Recorder(directory,dict(prompt_path='',questions=[]),[],control=args.control,data=args.data)
    recorder.metadata.update(experiment='idle-double-wake',keyword=KEYWORD,processing='formal idle DPDFNet -> ASR',
        cloud=False,playback=False,asr_window_s=2,asr_hop_s=1,enter_semantics='about-to-speak mark only')
    monitor=None;reason='error';status=1;marks=0
    try:
        from GuideBot.conversation.m260c import audio_settings
        options=audio_settings()
        recorder.metadata.update(asr_model=options['asr_model'],denoise_model=options['denoise_model'],
            asr_hotwords='小波 小波小波',acceptance_keyword=KEYWORD,agc=False,aec=False,vad_gate=False)
        if args.control is None:recorder.control=options.get('serial')
        if args.data is None:recorder.data=options.get('data_serial')
        monitor=IdleMonitor(recorder,options)
        monitor.worker.start();recorder.start()
        print('录音就绪；每次Enter标记后说“小波小波”，无需标记结束。日志：'+str(directory),flush=True)
        while True:
            recorder.check()
            readable,_,_=select.select([sys.stdin],[],[],.1)
            if not readable:continue
            line=sys.stdin.readline()
            if not line or line.strip().lower()=='stop':reason='complete';status=0;break
            if line.strip():print('仅空Enter标记，stop结束。',flush=True);continue
            marks+=1;mark_attempt(recorder,marks)
    except KeyboardInterrupt:reason='complete';status=0
    except Exception as error:
        recorder.error=str(error);print('实验失败：'+str(error),file=sys.stderr)
    finally:
        # Stop capture before draining DSP/ASR; keep Recorder event handles open.
        recorder.stopping.set()
        if recorder.thread.ident is not None:recorder.thread.join(timeout=20)
        if recorder.thread.is_alive():
            raise RuntimeError('采集未停止，不能安全关闭录音/识别文件')
        try:
            if monitor is not None:monitor.close()
        except Exception as error:
            recorder.error=str(error);status=1
        recorder.metadata['marks']=marks
        recorder.finish(reason)
        atomic_json(directory/'result.json',dict(status=status,reason=reason,marks=marks,
            wake=recorder.metadata.get('wake_result'),error=recorder.error))
        print('实验录音和日志：'+str(directory),flush=True)
    return status


if __name__=='__main__':raise SystemExit(main())

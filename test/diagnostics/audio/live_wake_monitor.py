"""Live frozen-best AEC/ASR observer. Detection only logs; it never controls playback."""
import queue
import threading
import time
import wave
import numpy as np


class LiveWakeMonitor:
    def __init__(self,recorder,on_error,*,detector_factory=None,echo_factory=None):
        # Load Torch/ASR before the native AEC libraries on Jetson.
        if detector_factory is None:
            from GuideBot.conversation.processing.wake import ASRWakeDetector, DEFAULT_ASR
            from GuideBot.task.guide.doubao import TourQuestionSession
            words = TourQuestionSession.interrupt_wake_words
            detector_factory = lambda: ASRWakeDetector(
                DEFAULT_ASR, keywords=words, hotwords=' '.join(words),
                max_keyword_gap_ms=TourQuestionSession.interrupt_max_keyword_gap_ms,
            )
        self.detector=detector_factory()
        try:
            if echo_factory is None:
                from GuideBot.conversation.processing.localvqe import LocalVQEEcho,installation
                echo_factory=lambda:LocalVQEEcho(0,model=installation()/'models/localvqe-v1.4-aec-200K-f32.gguf',threads=1)
            self.echo=echo_factory()
        except BaseException:
            self.detector.close();raise
        self.recorder,self.on_error=recorder,on_error
        self.queue=queue.Queue(maxsize=512);self.stopping=threading.Event()
        self.detector.trace=self.trace
        self.thread=threading.Thread(target=self.run,name='live-wake-aec',daemon=True)
        self.samples=0;self.hits=0;self.peak=0;self.error=None;self.wave=None;self.index=None

    def trace(self,kind,at=None,**fields):
        self.recorder.event(kind,at,**fields)

    def start(self):
        self.wave=wave.open(str(self.recorder.directory/'microphone-aec-16k.wav'),'wb')
        self.wave.setparams((1,2,16000,0,'NONE',''))
        self.index=(self.recorder.directory/'aec-index.jsonl').open('w')
        self.thread.start()

    def offer(self,seq,block,received):
        if self.stopping.is_set():return
        from GuideBot.robot.audio.m260c.array import mix_microphones
        pcm=mix_microphones(block).tobytes()
        try:
            self.queue.put_nowait((seq,pcm,received))
            self.peak=max(self.peak,self.queue.qsize())
        except queue.Full:
            self.on_error(RuntimeError('实时AEC队列已满；停止本次测试，不静默丢弃识别输入'))

    def reference(self,pcm,at,**fields):
        if not self.stopping.is_set() and fields.get('code')==0:
            self.echo.add_reference(pcm,at)

    def publish(self):
        for left,right in self.detector.last_hits_ms:
            self.hits+=1
            self.recorder.event('wake.detected',detection_id=self.hits,
                                audio_start_s=left/1000,audio_end_s=right/1000,
                                capture_samples_processed=self.samples)
            print('[唤醒识别 {}][+{:.3f}s] 检测到“小波小波”，讲稿继续播放。'.format(
                self.hits,time.monotonic()-self.recorder.started),flush=True)

    def process(self,pcm,received,seq):
        clean=self.echo.process(pcm,received)
        offset=self.samples;self.samples+=len(clean)//2
        self.wave.writeframes(clean)
        import json
        self.index.write(json.dumps(dict(sample_offset=offset,samples=len(clean)//2,capture_seq=seq,
            received_elapsed=received-self.recorder.started))+'\n');self.index.flush()
        if self.detector.detect(np.frombuffer(clean,'<i2')):self.publish()

    def run(self):
        expected=0
        try:
            while not self.stopping.is_set() or not self.queue.empty():
                try:seq,pcm,received=self.queue.get(timeout=.05)
                except queue.Empty:continue
                missing=(seq-expected)*256
                if missing:
                    self.recorder.event('wake.capture_gap',expected_seq=expected,actual_seq=seq,missing_samples=missing)
                    if 0<missing<=1024:self.process(bytes(missing*2),received-len(pcm)/32000,seq)
                    else:
                        self.echo.reset_timeline()
                        if missing<0:self.detector.reset()
                        else:self.detector.discontinuity(missing)
                expected=seq+1
                self.process(pcm,received,seq)
            self.detector.flush();self.publish()
        except Exception as error:
            self.error=str(error);self.on_error(error)

    def close(self):
        self.stopping.set()
        if self.thread.ident is not None:
            self.thread.join(timeout=30)
            if self.thread.is_alive():raise RuntimeError('实时识别线程未按时结束')
        stats=dict(hits=self.hits,processed_samples=self.samples,queue_peak_packets=self.peak,
                   skipped_asr_windows=self.detector.skipped_windows,
                   asr_inference_ms=list(self.detector.completed_ms),aec=dict(self.echo.stats),error=self.error)
        self.recorder.metadata['live_wake']=stats
        self.detector.close();self.echo.close()
        if self.wave:self.wave.close()
        if self.index:self.index.close()

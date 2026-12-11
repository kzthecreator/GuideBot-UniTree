"""Bounded capture/DSP separation, matching the live-wake diagnostic topology."""
import queue
import threading
import time

class CaptureWorker:
    def __init__(self, process, on_error, stats, capacity=None, trace=None, *, stage="dsp"):
        self.process,self.on_error,self.stats=process,on_error,stats
        self.stage = stage
        if capacity is None:
            from GuideBot.robot.audio.m260c.capture import CAPTURE_FRAMES
            capacity=int(8.192*16000/CAPTURE_FRAMES)
        self.stats[f'capture_{self.stage}_capacity_packets']=capacity
        self.queue=queue.Queue(maxsize=capacity)
        self.done=threading.Event();self.failed=threading.Event()
        self.thread=threading.Thread(target=self.run,name=f'm260c-{stage}',daemon=True)
        self.trace=trace;self.last_report=0.

    def start(self):self.thread.start()

    def offer(self,seq,block,received_at,context=None):
        if self.failed.is_set():return False
        try:self.queue.put_nowait((seq,block if isinstance(block, bytes) else block.copy(),received_at,time.monotonic(),context))
        except queue.Full:
            self.failed.set()
            self.on_error(RuntimeError(f'M260C {self.stage} queue full; audio capture stopped'))
            return False
        self.stats[f'capture_{self.stage}_queue_peak']=max(self.stats.get(f'capture_{self.stage}_queue_peak',0),self.queue.qsize())
        return True

    def run(self):
        try:
            while not self.done.is_set() or not self.queue.empty():
                try:seq,block,received_at,queued_at,context=self.queue.get(timeout=.05)
                except queue.Empty:continue
                delay=(time.monotonic()-queued_at)*1000
                self.stats[f'capture_{self.stage}_queue_delay_ms']=max(self.stats.get(f'capture_{self.stage}_queue_delay_ms',0.),delay)
                started=time.monotonic()
                self.process(seq,block,received_at,context)
                elapsed=(time.monotonic()-started)*1000
                self.stats[f'capture_{self.stage}_process_ms_max']=max(self.stats.get(f'capture_{self.stage}_process_ms_max',0.),elapsed)
                now=time.monotonic()
                if self.trace is not None and now-self.last_report>=2:
                    self.last_report=now
                    self.trace(f'capture.{self.stage}_health',queue_packets=self.queue.qsize(),queue_delay_ms=delay,
                               process_ms=elapsed,stages=self.stats.get(f'{self.stage}_stages_ms', {}))
        except Exception as error:
            self.failed.set();self.on_error(error)

    def close(self):
        self.done.set()
        self.thread.join(timeout=10)
        if self.thread.is_alive():raise RuntimeError('Capture DSP worker did not stop before releasing native state')

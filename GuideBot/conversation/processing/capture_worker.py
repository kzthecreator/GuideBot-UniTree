"""Bounded capture/DSP separation, matching the live-wake diagnostic topology."""
import queue
import threading
import time

class CaptureWorker:
    def __init__(self, process, on_error, stats, capacity=512):
        self.process,self.on_error,self.stats=process,on_error,stats
        self.queue=queue.Queue(maxsize=capacity)
        self.done=threading.Event();self.failed=threading.Event()
        self.thread=threading.Thread(target=self.run,name='m260c-dsp',daemon=True)

    def start(self):self.thread.start()

    def offer(self,seq,block,received_at,context=None):
        if self.failed.is_set():return False
        try:self.queue.put_nowait((seq,block.copy(),received_at,time.monotonic(),context))
        except queue.Full:
            self.failed.set()
            self.on_error(RuntimeError('M260C DSP queue full; capture stopped instead of silently dropping audio'))
            return False
        self.stats['capture_dsp_queue_peak']=max(self.stats.get('capture_dsp_queue_peak',0),self.queue.qsize())
        return True

    def run(self):
        try:
            while not self.done.is_set() or not self.queue.empty():
                try:seq,block,received_at,queued_at,context=self.queue.get(timeout=.05)
                except queue.Empty:continue
                delay=(time.monotonic()-queued_at)*1000
                self.stats['capture_dsp_queue_delay_ms']=max(self.stats.get('capture_dsp_queue_delay_ms',0.),delay)
                self.process(seq,block,received_at,context)
        except Exception as error:
            self.failed.set();self.on_error(error)

    def close(self):
        self.done.set()
        self.thread.join(timeout=10)
        if self.thread.is_alive():raise RuntimeError('Capture DSP worker did not stop before releasing native state')

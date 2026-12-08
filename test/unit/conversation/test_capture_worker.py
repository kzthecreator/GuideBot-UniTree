"""Slow AEC cannot block the serial reader; overflow aborts explicitly."""
import threading
import unittest
from unittest.mock import Mock
import numpy as np
from GuideBot.conversation.processing.capture_worker import CaptureWorker

class CaptureWorkerTests(unittest.TestCase):
    def test_blocked_dsp_keeps_capture_offers_fast_and_preserves_timestamps_and_context(self):
        entered=threading.Event();release=threading.Event();packets=[];errors=[]
        def process(seq,block,received,context):
            entered.set();release.wait(2);packets.append((seq,block.copy(),received,context))
        worker=CaptureWorker(process,errors.append,{})
        block=np.ones((256,8),dtype='<i2');worker.start()
        try:
            worker.offer(0,block,1.016,('original',))
            self.assertTrue(entered.wait(1))
            self.assertTrue(worker.offer(1,block,1.032,('resumed',)))
            block[:]=99
        finally:release.set();worker.close()
        self.assertEqual(errors,[])
        self.assertEqual([(r[0],r[2],r[3]) for r in packets],[(0,1.016,('original',)),(1,1.032,('resumed',))])
        self.assertTrue(np.all(packets[1][1]==1))

    def test_overflow_is_reported_instead_of_silent_drop(self):
        errors=[];worker=CaptureWorker(Mock(),errors.append,{},capacity=1)
        block=np.zeros((256,8),dtype='<i2')
        self.assertTrue(worker.offer(0,block,1))
        self.assertFalse(worker.offer(1,block,2))
        self.assertEqual(len(errors),1)
        self.assertTrue(worker.failed.is_set())

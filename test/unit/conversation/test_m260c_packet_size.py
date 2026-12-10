import unittest
import numpy as np
from GuideBot.robot.audio.m260c.capture import CAPTURE_FRAMES,CAPTURE_QUEUE_PACKETS
from GuideBot.robot.audio.m260c.device import blocks
from GuideBot.conversation.processing.capture_worker import CaptureWorker

class PacketSizeTests(unittest.TestCase):
    def test_native_32ms_payloads_reblock_to_16ms_without_sample_changes(self):
        samples=np.arange(512*8*5,dtype='<i2').reshape(-1,8)
        class Device:
            def audio(self):
                for offset in range(0,len(samples),512):yield samples[offset:offset+512].tobytes()
        out=list(blocks(Device(),CAPTURE_FRAMES))
        self.assertEqual(CAPTURE_FRAMES,256)
        self.assertTrue(all(block.shape==(256,8) for block in out))
        np.testing.assert_array_equal(np.concatenate(out),samples)

    def test_queues_do_not_increase_the_previous_time_budget(self):
        self.assertLessEqual(CAPTURE_QUEUE_PACKETS*CAPTURE_FRAMES/16000,128*.016)
        worker=CaptureWorker(lambda *a:None,lambda e:None,{})
        self.assertEqual(worker.queue.maxsize,512)
        self.assertLessEqual(worker.queue.maxsize*CAPTURE_FRAMES/16000,512*.016)

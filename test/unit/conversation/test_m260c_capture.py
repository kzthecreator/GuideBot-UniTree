"""Serial lifecycle checks using a simulated device, never opening real ports."""
from contextlib import contextmanager
import threading
import unittest
from unittest.mock import Mock, patch
import numpy as np
from GuideBot.robot.audio.m260c.capture import microphone_packets


class CaptureTests(unittest.TestCase):
    def test_stopped_session_does_not_open_a_device(self):
        stop=threading.Event();stop.set()
        with patch('GuideBot.robot.audio.m260c.capture.raw_audio') as device:
            self.assertEqual(list(microphone_packets(stop,{})),[])
        device.assert_not_called()

    def test_capture_is_timestamped_and_shutdown_closes_the_device(self):
        stop=threading.Event();closed=threading.Event();stats={}
        block=np.zeros((256,8),dtype='<i2')
        @contextmanager
        def device(*args):
            try:yield Mock()
            finally:closed.set()
        def blocks(*args):
            yield block
            stop.wait(1)
        with patch('GuideBot.robot.audio.m260c.capture.raw_audio',device), patch('GuideBot.robot.audio.m260c.capture.blocks',blocks):
            stream=microphone_packets(stop,stats)
            seq,actual,at=next(stream)
            self.assertEqual(seq,0);self.assertIs(actual,block);self.assertGreater(at,0)
            stop.set();stream.close()
        self.assertTrue(closed.is_set())
        self.assertEqual(stats['capture_queue_peak_packets'],1)

    def test_device_error_keeps_actionable_reason(self):
        stop=threading.Event()
        with patch('GuideBot.robot.audio.m260c.capture.raw_audio',side_effect=ValueError('missing control serial')):
            with self.assertRaisesRegex(RuntimeError,'missing control serial'):
                next(microphone_packets(stop,{}))

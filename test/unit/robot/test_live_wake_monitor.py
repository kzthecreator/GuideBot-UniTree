"""Actual AEC/ASR observer wiring with fake processors, without devices/models."""
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock,patch
import wave
import numpy as np

from test.diagnostics.audio.live_wake_monitor import LiveWakeMonitor
from test.diagnostics.audio.collect_wake_during_tour import WakeRecorder,main,Cancelled


class LiveWakeTests(unittest.TestCase):
    def test_live_audio_and_reference_only_print_hit_no_playback_control(self):
        with tempfile.TemporaryDirectory() as root:
            r=WakeRecorder(Path(root)/'recording');errors=[]
            detector=Mock();detector.detect.return_value=True
            detector.last_hits_ms=[(100.,500.)];detector.skipped_windows=0;detector.completed_ms=[20.]
            def flush():detector.last_hits_ms=[]
            detector.flush.side_effect=flush
            echo=Mock();echo.stats={};echo.process.side_effect=lambda pcm,received:pcm
            m=LiveWakeMonitor(r,errors.append,detector_factory=lambda:detector,echo_factory=lambda:echo)
            with patch('builtins.print') as output:
                m.start();m.reference(bytes(512),1.,code=0)
                m.offer(0,np.full((256,8),123,dtype='<i2'),1.016)
                m.close()
            r.finish('complete')
            self.assertFalse(errors);self.assertEqual(m.hits,1)
            echo.add_reference.assert_called_once_with(bytes(512),1.)
            detector.detect.assert_called_once()
            self.assertTrue(np.array_equal(detector.detect.call_args.args[0],np.full(256,123,dtype='<i2')))
            self.assertIn('讲稿继续播放',output.call_args.args[0])
            with wave.open(str(r.directory/'microphone-aec-16k.wav')) as w:self.assertEqual(w.getnframes(),256)
            rows=[json.loads(x) for x in (r.directory/'events.jsonl').read_text().splitlines()]
            self.assertEqual(sum(x['type']=='wake.detected' for x in rows),1)
            self.assertEqual(r.metadata['live_wake']['hits'],1)

    def test_small_capture_gap_fills_silence_and_large_gap_resets(self):
        with tempfile.TemporaryDirectory() as root:
            r=WakeRecorder(Path(root)/'recording');d=Mock();d.detect.return_value=False
            d.last_hits_ms=[];d.skipped_windows=0;d.completed_ms=[]
            echo=Mock();echo.stats={};echo.process.side_effect=lambda pcm,t:pcm
            m=LiveWakeMonitor(r,Mock(),detector_factory=lambda:d,echo_factory=lambda:echo)
            m.start();block=np.ones((256,8),dtype='<i2')
            for seq in [0,2,9]:m.offer(seq,block,seq*.016)
            m.close();r.finish('complete')
            self.assertEqual(echo.process.call_count,4)
            self.assertEqual(echo.process.call_args_list[1].args[0],bytes(512))
            echo.reset_timeline.assert_called_once();d.discontinuity.assert_called_once_with(1536)

    def test_enter_authorization_cancel_does_not_load_live_models(self):
        with patch('test.diagnostics.audio.collect_wake_during_tour.enter',side_effect=Cancelled()), \
             patch('test.diagnostics.audio.live_wake_monitor.LiveWakeMonitor') as monitor,patch('builtins.print'):
            self.assertEqual(main(['--detect-wake']),0)
            monitor.assert_not_called()

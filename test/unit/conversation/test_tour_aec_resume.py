"""AEC clock/reference continuity across stop, question and resumed playback."""
import threading
import unittest
from unittest.mock import Mock, patch
import numpy as np
from GuideBot.conversation.processing.frontend import Frontend
from GuideBot.conversation.m260c import M260CSession
from GuideBot.conversation.core import RealtimeSession

class Identity:
    def reset(self):pass
    def process(self,samples):return samples

class TourAECResumeTests(unittest.TestCase):
    def test_stage_reset_clears_reference_and_consumes_old_stop(self):
        from GuideBot.conversation.processing.reference import PlaybackEcho
        from test.unit.conversation.test_localvqe import FakeProcessor
        events = Mock()
        with patch('GuideBot.conversation.processing.localvqe.Processor', FakeProcessor):
            echo = PlaybackEcho(delay_ms=0, on_event=events)
        self.addCleanup(echo.close)
        echo.add_reference(bytes(512), 1.0)
        echo.stop_reference(1.016)
        self.assertTrue(echo.reset_on_playback)
        echo.reset_stage()
        self.assertFalse(echo.reset_on_playback)
        self.assertFalse(echo.reference)
        self.assertEqual(echo.reference_until, 0.0)
        events.reset_mock()
        echo.begin_playback('next-stage')
        events.assert_not_called()

    def test_aec_runs_only_during_narration_and_listening_pcm_is_preserved(self):
        echo=Mock();echo.stats={};echo.process.side_effect=lambda pcm,t:bytes(len(pcm))
        f=Frontend({'denoise_model':'unused'},tour=True,wake=Mock(),denoiser=Identity(),echo=echo)
        try:
            raw=np.full(256,100,dtype='<i2').tobytes()
            f.set_mode('tour_playback');f.process(raw,1.016,(0,'original'))
            f.set_mode('off');self.assertEqual(f.process(raw,1.032),[])
            f.set_mode('listen');a=f.process(raw,1.048);b=f.process(raw,1.064)
            self.assertEqual(b''.join(a+b),raw+raw[:128])
            f.set_mode('tour_playback');f.process(raw,1.080,(1,'resumed'))
            self.assertEqual(echo.process.call_count,2)
            self.assertEqual(echo.discard_pending.call_count,2)
        finally:f.close()

    def test_only_guide_narration_enables_aec_on_playback(self):
        from types import SimpleNamespace
        from GuideBot.task.guide.qwen import QwenTourSession

        session = QwenTourSession.__new__(QwenTourSession)
        session.tour = SimpleNamespace(session_id='test')
        session.frontend = Mock()
        session._set_audio_mode = Mock()
        session._enqueue = Mock()
        with patch.object(RealtimeSession, '_playback_event'):
            session._playback_event('playback.started', response_id='cloud-answer')
            session._set_audio_mode.assert_not_called()
            session._playback_event('playback.started', response_id='tour-test-1')
        session._set_audio_mode.assert_called_once_with('tour_playback')

    def test_actual_speaker_stop_is_forwarded_to_frontend_reference_timeline(self):
        session=M260CSession.__new__(M260CSession);session.frontend=Mock()
        with patch.object(RealtimeSession,'_playback_event'),patch('time.monotonic',return_value=12.5):
            session._playback_event('playback.stopped',reason='tour_question_begin')
        session.frontend.stop_playback.assert_called_once_with(12.5)

    def test_stale_captured_packet_is_discarded_before_dsp(self):
        s=M260CSession.__new__(M260CSession)
        s.capture_expected_seq=0;s.stats={'microphone_packets':0,'nonzero_packets':0}
        s.audio_diagnostic=None;s.frontend=Mock();s.frontend.snapshot.return_value=('listen',2)
        s.speaker=Mock();s.speaker.processing_token.return_value=None;s._queue_microphone=Mock()
        stale=(('tour_playback',1),(0,'old'))
        s._process_capture_packet(0,np.ones((256,8),dtype='<i2'),1.016,stale)
        s.frontend.process.assert_not_called();s.frontend.echo.process.assert_not_called()
        s._queue_microphone.assert_not_called()
        self.assertEqual(s.stats['capture_stale_packets'],1)

    def test_stopped_tail_cannot_shift_resumed_reference_into_old_stream(self):
        from GuideBot.conversation.processing.reference import PlaybackEcho
        from test.unit.conversation.test_localvqe import FakeProcessor
        with patch('GuideBot.conversation.processing.localvqe.Processor',FakeProcessor):
            echo=PlaybackEcho(delay_ms=0)
        f=Frontend({'denoise_model':'unused'},tour=True,wake=Mock(),denoiser=Identity(),echo=echo)
        try:
            f.set_mode('tour_playback')
            f.add_reference(np.full(16000,1000,dtype='<i2').tobytes(),1.,code=0)
            f.process(bytes(512),1.016,(0,'first'))
            self.assertEqual(len(echo.processor.references), 1)
            f.stop_playback(1.1)
            f.set_mode('off')
            for i in range(2,17):f.process(bytes(512),1.+i*.016)
            f.add_reference(np.full(3200,2000,dtype='<i2').tobytes(),1.256,code=0)
            f.set_mode('tour_playback');f.process(bytes(512),1.272,(1,'resumed'))
            self.assertEqual(len(echo.processor.references), 1)
            np.testing.assert_array_equal(echo.processor.references[-1],np.full(256,2000,dtype='<i2'))
            self.assertAlmostEqual(echo.capture_until,1.272)
            f.process(bytes(512),1.288,(1,'resumed'))
            self.assertEqual(len(echo.processor.references), 2)
        finally:f.close()

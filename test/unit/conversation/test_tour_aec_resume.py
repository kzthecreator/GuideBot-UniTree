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
    def test_resumed_reference_alignment_uses_measured_echo_delay(self):
        from GuideBot.conversation.processing.reference import PlaybackEcho
        from test.unit.conversation.test_localvqe import FakeProcessor

        with patch('GuideBot.conversation.processing.localvqe.Processor', FakeProcessor):
            echo = PlaybackEcho(align_on_resume=True)
        self.addCleanup(echo.close)
        echo.stop_reference(1.0)
        echo.begin_playback('resumed')
        reference = np.random.default_rng(42).integers(-3000, 3000, 64000, dtype=np.int16)
        near = np.zeros_like(reference)
        near[2880:] = reference[:-2880]
        echo.add_reference(reference.tobytes(), 2.0)
        echo._align_resumed_reference(near, reference, False)
        self.assertAlmostEqual(echo.delay, .164)
        self.assertAlmostEqual(echo.reference[0][0], 2.164)
        echo.reset_stage()
        self.assertEqual(echo.delay, 0.)
        self.assertEqual(echo.resume_shift, 0.)

    def test_stop_boundary_trims_aec_output_on_its_sample_clock(self):
        echo = Mock()
        echo.stats = {}
        echo.process.side_effect = lambda pcm, at: pcm
        frontend = Frontend({'interrupt_buffer': True, 'question_after_stop': True},
                            tour=True, wake=Mock(), denoiser=Identity(), echo=echo)
        self.addCleanup(frontend.close)
        token = (1, 'narration')
        frontend.set_mode('tour_playback')
        old = bytes(640)
        frontend.process(old, 1.000, token)
        self.assertFalse(frontend.interrupt_lookback)
        frontend.begin_interrupt_input(1.000, voice=True, token=token)
        self.assertEqual(frontend.process(old, 1.020), [])
        frontend.stop_playback(1.022, question=True)
        # The AEC output ends 8 ms before this packet's receive time.
        echo.output_end_at.return_value = 1.032
        crossing = np.arange(320, dtype='<i2').tobytes()
        self.assertEqual(frontend.process(crossing, 1.040), [])
        echo.output_end_at.return_value = 1.052
        frames = frontend.process(old, 1.060)
        self.assertEqual(bytes(frames[0]), crossing[320:] + old[:320])

    def test_question_lookback_starts_at_keyword_end_and_echo_stops_after_tail(self):
        echo = Mock()
        echo.stats = {}
        echo.process.side_effect = lambda pcm, at: pcm
        wake = Mock()
        wake.matched_end_at.return_value = 1.008
        frontend = Frontend({'denoise_model': 'unused', 'interrupt_buffer': True},
                            tour=True, wake=wake, denoiser=Identity(), echo=echo)
        self.addCleanup(frontend.close)
        token = (1, 'narration')
        frontend.set_mode('tour_playback')
        source = np.arange(768, dtype='<i2').tobytes()
        frame, = frontend.process(source[:512], 1.016, token)
        frame.capture_received_at = 1.016
        self.assertTrue(frontend.detect(frame, token))
        frontend.process(source[512:1024], 1.032, token)
        previous = frontend.snapshot()
        frontend.begin_interrupt_input(1.034, voice=True, token=token)
        self.assertTrue(frontend.accepts_interrupt_packet((previous, token), 1.032))
        frontend.stop_playback(1.038)
        frames = frontend.process(source[1024:], 1.048)
        self.assertEqual(b''.join(frames), source[256:])
        self.assertEqual(echo.process.call_count, 3)
        frontend.process(bytes(512), 1.120)
        self.assertEqual(echo.process.call_count, 3)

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

    def test_aec_suspends_through_pause_without_changing_uploaded_audio(self):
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
            echo.discard_pending.assert_not_called()
        finally:f.close()

    def test_actual_speaker_stop_is_forwarded_to_frontend_reference_timeline(self):
        session=M260CSession.__new__(M260CSession);session.frontend=Mock()
        with patch.object(RealtimeSession,'_playback_event'):
            session._playback_event('playback.stopped',reason='tour_question_begin',stop_finished=12.5)
        session.frontend.stop_playback.assert_called_once_with(12.5, question=True)

    def test_stale_captured_packet_does_not_run_echo_or_listening_framing(self):
        s=M260CSession.__new__(M260CSession)
        s.capture_expected_seq=0;s.stats={'microphone_packets':0,'nonzero_packets':0}
        s.audio_diagnostic=None;s.frontend=Mock();s.frontend.snapshot.return_value=('listen',2)
        s.speaker=Mock();s.speaker.processing_token.return_value=None;s._queue_microphone=Mock()
        stale=(('tour_playback',1),(0,'old'))
        s._process_capture_packet(0,np.ones((256,8),dtype='<i2'),1.016,stale)
        s.frontend.process.assert_not_called();s.frontend.advance_echo.assert_not_called()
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

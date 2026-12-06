"""Exercise the same frontend seam used by the Doubao capture worker."""
import json
import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import numpy as np
from GuideBot.conversation.processing.frontend import Frontend
from GuideBot.conversation.processing.agc2 import AGC2
from GuideBot.conversation.doubao import audio_settings


class Denoiser:
    def __init__(self): self.calls = self.resets = 0
    def reset(self): self.resets += 1
    def process(self, values):
        self.calls += 1
        return values + 100


class Gain:
    def __init__(self): self.pending = bytearray(); self.calls = 0; self.stats = {}
    def process(self, pcm):
        self.calls += 1
        return (np.frombuffer(pcm, '<i2') * 2).astype('<i2').tobytes()
    def close(self): pass


class FrontendTests(unittest.TestCase):
    def frontend(self, denoise=False, agc=False, tour=False, native=False):
        self.denoiser, self.gain, self.echo, self.wake = Denoiser(), Gain(), Mock(), Mock()
        self.wake.detect.return_value = True
        self.echo.stats = {}
        self.echo.process.side_effect = lambda pcm, at: pcm
        self.record = Mock()
        options = dict(listen_denoise=denoise, listen_agc=agc, denoise_model='unused')
        return Frontend(options, tour=tour, wake=self.wake, denoiser=self.denoiser,
                        agc=AGC2() if native else self.gain, echo=self.echo, record=self.record)

    def test_listening_four_independent_switch_combinations_and_20ms_packets(self):
        for denoise in [False, True]:
            for agc in [False, True]:
                with self.subTest(denoise=denoise, agc=agc):
                    f = self.frontend(denoise, agc)
                    try:
                        f.set_mode('listen')
                        source = np.arange(1280, dtype='<i2')
                        frames = [frame for i in range(0, 1280, 256)
                                  for frame in f.process(source[i:i+256].tobytes(), i/16000)]
                        self.assertEqual([len(x) for x in frames], [640]*4)
                        expected = (source + 100 if denoise else source) * (2 if agc else 1)
                        self.assertEqual(b''.join(frames), expected.astype('<i2').tobytes())
                        self.assertEqual(self.denoiser.calls, 5 if denoise else 0)
                        self.assertEqual(self.gain.calls, 5 if agc else 0)
                        self.echo.process.assert_not_called()
                        self.wake.detect.assert_not_called()
                    finally: f.close()

    def test_native_gain_10ms_to_20ms_stream_has_no_lost_samples(self):
        source = np.rint(np.sin(np.arange(16000)*.13)*1100).astype('<i2').tobytes()
        ref = AGC2()
        try: expected = ref.process(source)
        finally: ref.close()
        f = self.frontend(agc=True, native=True)
        try:
            f.set_mode('listen')
            output = b''.join(frame for i in range(0,len(source),512)
                              for frame in f.process(source[i:i+512],i/32000))
            self.assertEqual(output, expected)
        finally: f.close()

    def test_static_wake_always_denoises_without_agc_or_vad(self):
        f = self.frontend(denoise=False, agc=True)
        try:
            f.set_mode('wake')
            frame, = f.process(bytes(512), 1)
            self.assertTrue(f.detect(frame))
            self.assertEqual(frame, (np.ones(256,dtype='<i2')*100).tobytes())
            self.assertEqual(self.denoiser.calls,1)
            self.assertEqual(self.gain.calls,0)
            self.echo.process.assert_not_called()
        finally: f.close()

    def test_tour_only_uses_aec_with_valid_playback_and_rejects_stale_frames(self):
        f = self.frontend(denoise=True, agc=True, tour=True)
        try:
            f.set_mode('tour_playback')
            self.assertEqual(f.process(bytes(512), 0, None), [])
            self.echo.process.assert_not_called()
            token = (1,'response')
            frame, = f.process(bytes(512), 1, token)
            self.echo.begin_playback.assert_called_once_with('response')
            self.assertTrue(f.detect(frame,token))
            self.assertFalse(f.detect(frame,(2,'other')))
            self.assertEqual(self.denoiser.calls,0)
            self.assertEqual(self.gain.calls,0)
            f.set_mode('listen')
            self.assertFalse(f.current(frame,token))
        finally: f.close()

    def test_waiting_reply_off_does_not_denoise_gain_echo_or_detect(self):
        f = self.frontend(denoise=True, agc=True, tour=True)
        try:
            for i in range(5): self.assertEqual(f.process(bytes(512),i,(0,'old')),[])
            self.assertEqual(self.denoiser.calls,0)
            self.assertEqual(self.gain.calls,0)
            self.echo.process.assert_not_called()
            self.wake.detect.assert_not_called()
        finally: f.close()

    def test_mode_change_and_capture_gap_do_not_join_old_samples(self):
        f = self.frontend()
        try:
            f.set_mode('listen')
            self.assertEqual(f.process(bytes(512),0),[])
            f.set_mode('off'); f.process(bytes(512),1)
            f.set_mode('listen')
            self.assertEqual(f.process(bytes([1])*512,2),[])
            f.reset_capture()
            self.assertEqual(f.process(bytes([2])*512,3),[])
            frame, = f.process(bytes([3])*512,4)
            self.assertEqual(frame,bytes([2])*512+bytes([3])*128)
        finally: f.close()

    def test_options_defaults_and_strict_independent_environment_overrides(self):
        with patch.dict(os.environ,{},clear=True):
            defaults=audio_settings()
            self.assertFalse(defaults['listen_denoise'])
            self.assertTrue(defaults['listen_agc'])
            self.assertEqual(defaults['wake_words'],['小创'])
            for dn in ['0','1']:
                for agc in ['0','1']:
                    with patch.dict(os.environ,GUIDEBOT_DOUBAO_LISTEN_DENOISE=dn,
                                    GUIDEBOT_DOUBAO_LISTEN_AGC=agc):
                        result=audio_settings()
                        self.assertEqual(result['listen_denoise'],dn=='1')
                        self.assertEqual(result['listen_agc'],agc=='1')
            with patch.dict(os.environ,GUIDEBOT_DOUBAO_LISTEN_AGC='maybe'):
                with self.assertRaises(ValueError):audio_settings()


class PlaybackFenceTests(unittest.TestCase):
    def test_estimated_drain_ends_aec_without_shortening_remote_tail_allowance(self):
        import threading,time
        from GuideBot.conversation.playback import StreamingSpeaker
        speaker=StreamingSpeaker(threading.Event(),Mock())
        speaker._processing_stream_id='response'
        speaker._processing_active=True
        speaker._playback_until=time.monotonic()+.1
        self.assertEqual(speaker.processing_token(),(0,'response'))
        speaker.mark_drained('response')
        self.assertIsNone(speaker.processing_token())
        self.assertTrue(speaker.is_playing())

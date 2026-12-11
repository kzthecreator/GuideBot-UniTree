"""Production tour uses the verified direct zero-delay AEC without calibration."""
from unittest.mock import Mock,patch
import unittest
import numpy as np
from GuideBot.conversation.processing.localvqe import LocalVQEEcho
from GuideBot.conversation.processing.reference import PlaybackEcho
from GuideBot.conversation.processing.frontend import Frontend
from test.unit.conversation.test_localvqe import FakeProcessor


class PlaybackEchoTests(unittest.TestCase):
    def test_direct_reference_and_pcm_equal_baseline_without_playback_reset(self):
        with patch('GuideBot.conversation.processing.localvqe.Processor',FakeProcessor):
            baseline=LocalVQEEcho(0);trace=Mock();far=[]
            echo=PlaybackEcho(delay_ms=0,on_event=None)
            echo.on_far=lambda pcm:far.append(pcm)
            mic=np.arange(512,dtype='<i2').tobytes();ref=np.arange(512,dtype='<i2').tobytes()
            baseline.add_reference(ref,1.)
            echo.add_reference(ref,1.,response_id='narration',code=0)
            self.assertEqual(echo.process(mic[:512],1.016),baseline.process(mic[:512],1.016))
            before=list(echo.reference);echo.begin_playback('next-segment')
            self.assertEqual(len(echo.reference),len(before))
            self.assertEqual(echo.process(mic[512:],1.032),baseline.process(mic[512:],1.032))
            self.assertEqual(b''.join(far),ref)
            self.assertFalse(echo.stats['calibration_enabled'])
            self.assertEqual(echo.stats['reference_delay_ms'],0)
            self.assertEqual(len(echo.processor.references),2)
            echo.close();baseline.close()

    def test_output_end_excludes_pending_samples(self):
        with patch('GuideBot.conversation.processing.localvqe.Processor', FakeProcessor):
            echo = PlaybackEcho()
        self.addCleanup(echo.close)
        output = echo.process(bytes(640), 1.020)
        self.assertEqual(len(output), 512)
        self.assertAlmostEqual(echo.output_end_at(), 1.016)

    def test_frontend_constructs_direct_echo_at_zero_delay(self):
        with patch('GuideBot.conversation.processing.frontend.PlaybackEcho') as factory:
            f=Frontend({'aec_threads':1},tour=True,wake=Mock(),denoiser=Mock())
            kwargs=factory.call_args.kwargs
            self.assertEqual(kwargs['delay_ms'],0);self.assertEqual(kwargs['threads'],1)
            self.assertNotIn('calibrate',kwargs)
            self.assertTrue(str(kwargs['model']).endswith('localvqe-v1.4-aec-200K-f32.gguf'))
            f.close()
        with patch('GuideBot.conversation.processing.frontend.PlaybackEcho') as factory:
            f=Frontend({},tour=False,wake=Mock(),denoiser=Mock())
            factory.assert_not_called();f.close()

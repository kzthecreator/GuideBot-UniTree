import ctypes
import threading
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'GuideBot/conversation'))
from GuideBot.conversation.processing.localvqe import LocalVQEEcho, Processor
from GuideBot.conversation.stepfun import RealtimeSession


class FakeProcessor:
    def __init__(self, **kwargs):
        self.model = Path('fake.gguf')
        self.references = []
    def process(self, near, ref, streaming=False):
        self.references.append(ref.copy())
        return near.copy()
    def reset(self):
        self.references.clear()
    def close(self):
        pass


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.mock = patch('GuideBot.conversation.processing.localvqe.Processor', FakeProcessor)
        self.mock.start()
        self.addCleanup(self.mock.stop)

    def test_partial_frames_preserve_sample_order(self):
        echo = LocalVQEEcho()
        pcm = np.arange(512, dtype='<i2').tobytes()
        self.assertEqual(echo.process(pcm[:160], .005), b'')
        actual = echo.process(pcm[160:], .032)
        self.assertEqual(actual, pcm)
        self.assertEqual(echo.stats['frames'], 2)

    def test_arrival_jitter_does_not_shift_sample_reference(self):
        echo = LocalVQEEcho()
        ref = np.arange(512, dtype='<i2')
        echo.add_reference(ref.tobytes(), 1)
        echo.process(bytes(512), 1.016)
        echo.process(bytes(512), 1.037)
        np.testing.assert_array_equal(np.concatenate(echo.processor.references), ref)

    def test_explicit_delay_and_stop_trim(self):
        echo = LocalVQEEcho(delay_ms=100)
        echo.add_reference(bytes(3200), 1)
        self.assertAlmostEqual(echo.reference[0][0], 1.1)
        echo.stop_reference(1.15)
        self.assertEqual(len(echo.reference[0][1]), 800)
        echo.add_reference(bytes(512), 1.2)
        self.assertAlmostEqual(echo.reference[-1][0], 1.3)

    def test_reference_and_stop_do_not_wait_for_inference(self):
        echo = LocalVQEEcho()
        entered, release, updated = threading.Event(), threading.Event(), threading.Event()
        original = echo.processor.process
        def blocked(*args, **kwargs):
            entered.set()
            if not release.wait(3):
                raise RuntimeError('test inference timed out')
            return original(*args, **kwargs)
        echo.processor.process = blocked
        worker = threading.Thread(target=lambda: echo.process(bytes(512), 1.016))
        worker.start()
        def update():
            echo.add_reference(bytes(6400), 1.1)
            echo.stop_reference(1.2)
            updated.set()
        reference = threading.Thread(target=update)
        try:
            self.assertTrue(entered.wait(1))
            reference.start()
            self.assertTrue(updated.wait(1), 'playback reference blocked behind native inference')
        finally:
            release.set()
            worker.join(3)
            if reference.ident is not None:
                reference.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(echo.stats['frames'], 1)

    def test_speaker_continues_submitting_while_aec_is_blocked(self):
        from GuideBot.conversation.playback import StreamingSpeaker
        from unittest.mock import Mock
        import time
        echo = LocalVQEEcho()
        entered, release, sent = threading.Event(), threading.Event(), threading.Event()
        errors, calls = [], []
        def blocked(near, ref, streaming=False):
            entered.set()
            release.wait(4)
            return near.copy()
        echo.processor.process = blocked
        mic = threading.Thread(target=lambda: echo.process(bytes(512), time.monotonic()))
        client = Mock()
        client.SetVolume.return_value = 0
        def play(*args):
            calls.append(time.monotonic())
            if len(calls) >= 3:
                sent.set()
            return 0, None
        client.PlayStream.side_effect = play
        speaker = StreamingSpeaker(threading.Event(), errors.append, chunk_ms=200,
                                   on_reference=lambda pcm, at, **kw: echo.add_reference(pcm, at))
        with patch('GuideBot.conversation.playback.load_audio_sdk', return_value=(Mock(), lambda: client)):
            try:
                mic.start()
                self.assertTrue(entered.wait(1))
                speaker.feed('test', bytes(48000))
                speaker.finish('test')
                self.assertTrue(speaker.start())
                self.assertTrue(sent.wait(2), 'AEC blocked SDK audio submissions')
                self.assertFalse(release.is_set())
            finally:
                release.set()
                speaker.close()
                mic.join(3)
        self.assertEqual(errors, [])

    def test_reset_discards_partial_capture_and_native_history(self):
        echo = LocalVQEEcho()
        echo.process(bytes(160), .005)
        echo.reset_timeline()
        self.assertIsNone(echo.capture_until)
        self.assertEqual(echo.pending, b'')
        self.assertEqual(echo.stats['timeline_resets'], 1)
        self.assertEqual(echo.process(bytes(512), 2.016), bytes(512))

    def test_close_waits_for_native_process(self):
        echo = LocalVQEEcho()
        echo.close()
        echo.close()
        with self.assertRaisesRegex(RuntimeError, 'closed'):
            echo.process(bytes(512), 1.)


class NativeTests(unittest.TestCase):
    def test_model_gate_disabled_shape_and_lifecycle(self):
        processor = Processor()
        try:
            getter = processor.lib.localvqe_get_noise_gate
            getter.argtypes = [ctypes.c_size_t, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_float)]
            getter.restype = ctypes.c_int
            enabled, threshold = ctypes.c_int(), ctypes.c_float()
            self.assertEqual(getter(processor.context, ctypes.byref(enabled), ctypes.byref(threshold)), 0)
            self.assertEqual(enabled.value, 0)
            zero = np.zeros(256, dtype='<i2')
            output = processor.process(zero, zero, streaming=True)
            self.assertEqual(output.shape, zero.shape)
            self.assertLessEqual(int(np.abs(output.astype(int)).max()), 1)
            with self.assertRaises(ValueError):
                processor.process(zero, zero[:100], streaming=True)
        finally:
            processor.reset()
            processor.close()
            processor.close()
        with self.assertRaises(RuntimeError):
            processor.process(zero, zero, streaming=True)

    def test_realtime_start_selects_localvqe_before_connect(self):
        with patch('GuideBot.conversation.stepfun.LocalVQEEcho') as factory, patch('GuideBot.conversation.stepfun.websocket.WebSocketApp') as socket:
            socket.side_effect = RuntimeError('stop before network')
            import tempfile
            with tempfile.TemporaryDirectory() as directory:
                session = RealtimeSession('dummy', Path(directory), aec=True, vector_store_id='test')
                with self.assertRaisesRegex(RuntimeError, 'stop before network'):
                    session.start()
                factory.assert_called_once_with(0)
                session.stop()


if __name__ == '__main__':
    unittest.main()

"""Replay ordered capture gaps with a deliberately unfinished ASR task."""
from concurrent.futures import Future
import threading
import unittest
from unittest.mock import Mock, patch

import numpy as np
from GuideBot.conversation.providers.doubao.session import DoubaoSession
from GuideBot.conversation.m260c import WakeWord
from GuideBot.conversation.processing.frontend import Frontend, SMALL_GAP_SAMPLES
from GuideBot.conversation.processing.wake import ASRWakeDetector


class ControlledPool:
    def __init__(self): self.jobs = []
    def submit(self, function, samples, start, *args):
        job = Future()
        job.set_running_or_notify_cancel()  # Real in-flight inference cannot cancel.
        self.jobs.append((job, samples.copy(), start))
        return job
    def shutdown(self, **kwargs): pass


def detector():
    d = ASRWakeDetector.__new__(ASRWakeDetector)
    d.pending = np.empty(0, dtype='<i2')
    d.job = None
    d.completed_ms = []
    d.skipped_windows = 0
    d.window_submitted = False
    d.pending_start = 0
    d.previous_span = None
    d.last_hits_ms = []
    d.trace = None
    d.pool = ControlledPool()
    d.vad_pool = ControlledPool()
    return d


class IdentityDenoiser:
    def __init__(self): self.inputs = []; self.resets = 0
    def reset(self): self.resets += 1
    def process(self, samples):
        self.inputs.append(samples.copy())
        return samples.copy()


class GapTests(unittest.TestCase):
    def frontend(self, tour=False):
        self.d = detector()
        w = WakeWord.__new__(WakeWord); w.detector = self.d
        self.den = IdentityDenoiser()
        self.echo = Mock(); self.echo.stats = {}
        self.echo.process.side_effect = lambda pcm, at: pcm
        self.f = Frontend({'denoise_model': 'unused'}, tour=tour, wake=w,
                          denoiser=self.den, echo=self.echo)
        self.addCleanup(self.f.close)
        return self.f

    def test_small_gap_fills_exact_duration_without_resetting_window(self):
        f = self.frontend(); f.set_mode('wake')
        for frame in f.process(np.ones(256,dtype='<i2').tobytes(), 1): f.detect(frame)
        resets = self.den.resets
        frames = f.process((np.ones(256,dtype='<i2')*2).tobytes(), 2, gap_samples=SMALL_GAP_SAMPLES)
        for frame in frames: f.detect(frame)
        expected = np.r_[np.ones(256),np.zeros(SMALL_GAP_SAMPLES),np.ones(256)*2]
        np.testing.assert_array_equal(self.d.pending, expected)
        self.assertEqual(self.den.resets, resets)
        self.assertEqual(f.stats['gap_filled_samples'], SMALL_GAP_SAMPLES)
        self.assertEqual(f.stats['gap_resets'], 0)

    def test_large_gap_retains_complete_inflight_job_and_clears_overlap(self):
        f = self.frontend(); f.set_mode('wake')
        frame, = f.process(bytes(32000*2), 2); self.assertFalse(f.detect(frame))
        old_job = self.d.job; old_epoch = f.epoch
        marker, following = f.process(bytes([1])*512, 3, gap_samples=1280)
        self.assertTrue(f.current(frame))  # Capture gap does not change mode ownership.
        self.assertEqual(f.epoch, old_epoch)
        self.assertFalse(f.detect(marker))
        self.assertIs(self.d.job, old_job)
        self.assertEqual(len(self.d.pending), 0)
        self.assertEqual(self.d.pending_start, 32000+1280)
        old_job.set_result(([(100,300)], .1))
        self.assertTrue(f.detect(following))
        self.assertEqual(len(self.d.pending), 256)
        self.assertEqual(f.stats['gap_resets'], 1)

    def test_no_asr_window_joins_audio_across_large_gap(self):
        f = self.frontend(); f.set_mode('wake')
        before, = f.process(bytes([1])*20000, 1); f.detect(before)
        for frame in f.process(bytes([2])*44000, 3, gap_samples=1280): f.detect(frame)
        self.assertEqual(self.d.pool.jobs, [])  # Only 22000 new samples, not 32000.
        next_frame, = f.process(bytes([3])*20000, 4); f.detect(next_frame)
        job, samples, offset = self.d.pool.jobs[0]
        self.assertEqual(offset,10000+1280)
        self.assertEqual(samples.tobytes(),bytes([2])*44000+bytes([3])*20000)

    def test_repeated_large_gaps_keep_preceding_job_without_fabricating_windows(self):
        f = self.frontend(); f.set_mode('wake')
        frame, = f.process(bytes(64000), 2); f.detect(frame); job=self.d.job
        for _ in range(3):
            for frame in f.process(bytes(512), 3, gap_samples=1280): f.detect(frame)
        self.assertIs(self.d.job, job)
        self.assertEqual(len(self.d.pool.jobs), 1)
        job.set_result(([(100,300)], .1))
        frame, = f.process(bytes(512), 4)
        self.assertTrue(f.detect(frame))

    def test_mode_transition_still_rejects_preceding_task(self):
        f=self.frontend(); f.set_mode('wake')
        old,=f.process(bytes(64000),2);f.detect(old);job=self.d.job
        marker,following=f.process(bytes(512),3,gap_samples=1280)
        f.set_mode('off');f.set_mode('wake')
        job.set_result(([(100,300)],.1))
        self.assertFalse(f.detect(marker));self.assertFalse(f.detect(following))
        new,=f.process(bytes(512),4)
        self.assertFalse(f.detect(new))

    def test_new_playback_token_still_rejects_preceding_task(self):
        f=self.frontend(tour=True);f.set_mode('tour_playback');token=(1,'a')
        old,=f.process(bytes(64000),2,token);f.detect(old,token);job=self.d.job
        for frame in f.process(bytes(512),3,token,gap_samples=1280):f.detect(frame,token)
        job.set_result(([(100,300)],.1))
        new_token=(2,'b');new,=f.process(bytes(512),4,new_token)
        self.assertFalse(f.detect(old,new_token));self.assertFalse(f.detect(new,new_token))
        self.echo.reset_timeline.assert_called_once()

    def test_listening_padding_preserves_raw_pcm_and_20ms_framing(self):
        f=self.frontend();f.set_mode('listen')
        a=bytes([1])*512;b=bytes([2])*512;c=bytes([3])*384
        self.assertEqual(f.process(a,1),[])
        frames=f.process(b,2,gap_samples=256)+f.process(c,3)
        self.assertEqual([len(v) for v in frames],[640]*3)
        self.assertEqual(b''.join(frames),a+bytes(512)+b+c)
        self.assertEqual(f.stats['listen_samples'],960)
        self.assertEqual(self.den.inputs,[])

    def test_large_listening_gap_discards_only_partial_packet(self):
        f=self.frontend();f.set_mode('listen');self.assertEqual(f.process(bytes([1])*512,1),[])
        self.assertEqual(f.process(bytes([2])*512,2,gap_samples=1280),[])
        frame,=f.process(bytes([3])*128,3)
        self.assertEqual(frame,bytes([2])*512+bytes([3])*128)
        self.assertFalse(frame.gap_samples)

    def test_capture_worker_routes_small_and_large_gaps_in_audio_order(self):
        f=self.frontend();f.set_mode('wake')
        s=DoubaoSession.__new__(DoubaoSession);s.frontend=f;s.stopping=threading.Event()
        s.capture_ready=threading.Event()
        s.stats={'microphone_packets':0,'nonzero_packets':0};s.audio_options={};s.audio_diagnostic=None
        s.speaker=Mock();s.speaker.processing_token.return_value=None
        s._audio_trace=Mock();s._queue_microphone=Mock();s.fail=Mock()
        from GuideBot.robot.audio.m260c.capture import CAPTURE_FRAMES
        packets=[(seq,np.ones((CAPTURE_FRAMES,8),dtype='<i2'),seq*CAPTURE_FRAMES/16000) for seq in [0,2,8]]
        with patch('GuideBot.robot.audio.m260c.capture.microphone_packets',return_value=iter(packets)):s._capture()
        s.fail.assert_not_called()
        self.assertEqual([c.kwargs['policy'] for c in s._audio_trace.call_args_list if c.args[0]=='capture.gap'],['silence','reset_window'])
        queued=[c.args[0] for c in s._queue_microphone.call_args_list]
        self.assertEqual([v.gap_samples for v in queued],[0,0,0,5*CAPTURE_FRAMES,0])
        self.assertTrue(all(f.current(v) for v in queued))

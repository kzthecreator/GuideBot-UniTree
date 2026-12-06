"""M260C processing policy, sample framing and stale-frame fences."""
import threading
from pathlib import Path

import numpy as np

from .agc2 import AGC2
from .denoise import DPDFNet
from .reference import CalibratedEcho
from .localvqe import installation

MODEL = 'localvqe-v1.4-aec-200K-f32.gguf'


class AudioFrame(bytes):
    def __new__(cls, pcm, mode, epoch, token):
        obj = super().__new__(cls, pcm)
        obj.mode, obj.epoch, obj.token = mode, epoch, token
        return obj


class Frontend:
    """Return 20 ms listening frames or wake audio; never send cloud events."""
    modes = {'off', 'wake', 'listen', 'tour_playback'}

    def __init__(self, options, *, tour, wake, trace=None, record=None,
                 denoiser=None, agc=None, echo=None):
        self.options, self.tour, self.wake = options, tour, wake
        self.trace, self.record = trace, record
        self.denoise = denoiser if denoiser is not None else DPDFNet(Path(options['denoise_model']))
        self.agc = self.echo = None
        try:
            self.agc = (agc if agc is not None else AGC2()) if options['listen_agc'] else None
            self.echo = (echo if echo is not None else CalibratedEcho(
                model=installation()/'models'/MODEL, threads=options.get('aec_threads', 1),
                calibrate=True, on_event=trace)) if tour else None
        except BaseException:
            if self.agc is not None:
                self.agc.close()
            raise
        if self.echo is not None:
            self.echo.on_far = lambda pcm: self._record('aec-reference', pcm)
        self.state_lock = threading.Lock()
        self.mode, self.epoch = 'off', 0
        self.key = self.wake_key = None
        self.pending = bytearray()
        self.closed = False
        self.stats = {'listen_samples': 0, 'wake_samples': 0, 'aec_samples': 0}

    def _record(self, name, pcm):
        if pcm and self.record:
            self.record(name, pcm)

    def set_mode(self, mode):
        if mode not in self.modes:
            raise ValueError('Unknown microphone mode: ' + str(mode))
        with self.state_lock:
            if mode != self.mode:
                self.mode = mode
                self.epoch += 1
            return self.epoch

    def snapshot(self):
        with self.state_lock:
            return self.mode, self.epoch

    def current(self, frame, token=None):
        mode, epoch = self.snapshot()
        return (not self.closed and frame.mode == mode and frame.epoch == epoch
                and (mode != 'tour_playback' or frame.token == token))

    def reset_capture(self):
        with self.state_lock:
            self.epoch += 1
        self.key = None
        self.pending.clear()

    def add_reference(self, pcm, submitted_at, **details):
        if not self.closed and self.echo is not None and details.get('code') == 0:
            self.echo.add_reference(pcm, submitted_at, **details)

    def process(self, pcm, received_at, token=None):
        mode, epoch = self.snapshot()
        key = (mode, epoch, token if mode == 'tour_playback' else None)
        if key != self.key:
            self.pending.clear()
            self.denoise.reset()
            if self.agc is not None:
                self.agc.pending.clear()
            if self.echo is not None:
                self.echo.discard_pending()
                if mode == 'tour_playback' and token is not None:
                    self.echo.begin_playback(token[1])
            self.key = key
            if self.trace:
                self.trace('frontend.mode', mode=mode, epoch=epoch, playback_token=token)
        raw = np.frombuffer(pcm, '<i2')
        if mode == 'off' or (mode == 'tour_playback' and token is None):
            return []
        if mode == 'tour_playback':
            result = self.echo.process(pcm, received_at)
            self.stats['aec_samples'] += len(result)//2
            self._record('microphone-aec', result)
        else:
            if mode == 'wake' or self.options['listen_denoise']:
                clean = self.denoise.process(raw)
                result = clean.tobytes()
                self._record('microphone-denoise', result)
            else:
                result = pcm
            if mode == 'listen' and self.agc is not None:
                result = self.agc.process(result)
                self._record('microphone-agc', result)
        frames = []
        if mode == 'listen':
            self.pending.extend(result)
            while len(self.pending) >= 640:
                frames.append(AudioFrame(bytes(self.pending[:640]), mode, epoch, None))
                del self.pending[:640]
            self.stats['listen_samples'] += sum(len(frame)//2 for frame in frames)
        elif result:
            self._record('wake-input', result)
            self.stats['wake_samples'] += len(result)//2
            frames.append(AudioFrame(result, mode, epoch, token))
        return frames

    def detect(self, frame, token=None):
        if frame.mode not in {'wake', 'tour_playback'} or not self.current(frame, token):
            return False
        key = frame.mode, frame.epoch, frame.token
        if self.wake_key != key:
            self.wake.reset()
            self.wake_key = key
        return self.wake.detect(frame)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.wake.close()
        if self.agc is not None:
            self.agc.close()
            self.stats['agc'] = dict(self.agc.stats)
        if self.echo is not None:
            self.echo.close()
            self.stats['aec'] = dict(self.echo.stats)

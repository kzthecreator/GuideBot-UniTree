"""Asynchronous playback references and per-playback alignment for LocalVQE."""
from collections import deque
import threading
import time
import numpy as np
from scipy.signal import correlate
from .localvqe import LocalVQEEcho
RATE = 16000
REFERENCE_QUEUE_BLOCKS = 32


class PlaybackEcho(LocalVQEEcho):
    """Streaming AEC with a fresh processor and optional alignment on resume."""

    def __init__(self, *args, on_event=None, align_on_resume=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.on_event = on_event
        self.on_far = None
        self.reset_on_playback = False
        self.align_on_resume = align_on_resume
        self.base_delay = self.delay
        self.resume_calibration = None
        self.resume_shift = 0.
        self.stats.update(adapter='PlaybackEcho', reference_delay_ms=self.delay*1000)

    def begin_playback(self, response_id):
        with self.process_lock:
            reset = self.reset_on_playback
            if reset:
                self.processor.reset()
                with self.lock:
                    if self.resume_shift:
                        self.reference = deque((start - self.resume_shift, pcm)
                                               for start, pcm in self.reference)
                        self.reference_until -= self.resume_shift
                        self.resume_shift = 0.
                        self.delay = self.base_delay
                    self.pending.clear()
                    self.capture_until = None
                if self.align_on_resume:
                    self.resume_calibration = (bytearray(), bytearray())
                self.reset_on_playback = False
            self.stats['playback_response_id'] = response_id
            self.stats['calibration_enabled'] = self.align_on_resume
        if reset and self.on_event is not None:
            self.on_event('aec.processor_reset_after_stop', response_id=response_id)

    def stop_reference(self, stopped_at):
        with self.process_lock:
            super().stop_reference(stopped_at)
            self.reset_on_playback = True
            self.resume_calibration = None

    def reset_stage(self):
        self.reset_timeline()
        with self.process_lock:
            self.reset_on_playback = False
            self.resume_calibration = None
            self.resume_shift = 0.
            with self.lock:
                self.delay = self.base_delay
                self.reference.clear()
                self.reference_until = 0.0

    def add_reference(self, pcm, submitted_at, **details):
        timing = {} if self.on_event is not None else None
        start = super().add_reference(pcm, submitted_at, timing=timing)
        if self.on_event is not None:
            self.on_event('reference.accepted', submitted_at=submitted_at,
                          reference_start=start, **timing, **details)
        return start

    def process(self, pcm, received_at):
        return super().process(pcm, received_at, trace=self.on_event, on_far=self.on_far,
                               observe=self._align_resumed_reference if self.resume_calibration is not None else None)

    def _align_resumed_reference(self, near, far, reset_clock):
        if self.resume_calibration is None:
            return
        captured, reference = self.resume_calibration
        if reset_clock:
            captured.clear()
            reference.clear()
        captured.extend(near.tobytes())
        reference.extend(far.tobytes())
        if len(captured) < 4 * RATE * 2:
            return
        self.resume_calibration = None
        lag, confidence = reference_lag(captured, reference)
        # Keep a short reference lead for the streaming canceller.
        shift = max(0., lag - .016) if confidence >= .45 and .08 <= lag <= .30 else 0.
        if shift:
            with self.lock:
                self.reference = deque((start + shift, samples) for start, samples in self.reference)
                self.reference_until += shift
                self.resume_shift = self.delay = shift
            self.processor.reset()
        if self.on_event is not None:
            self.on_event('aec.resume_reference_aligned', correlation=confidence,
                          measured_ms=lag * 1000, applied_ms=shift * 1000)


def reference_lag(captured, reference):
    search = int(.4 * RATE)
    mic = np.frombuffer(captured, '<i2').astype(float)[search:]
    ref = np.frombuffer(reference, '<i2').astype(float)
    cross = correlate(ref, mic, mode='valid', method='fft')
    energy = np.r_[0., np.cumsum(ref * ref)]
    reference_energy = energy[len(mic):] - energy[:-len(mic)]
    scores = abs(cross) / np.sqrt(np.maximum(1., reference_energy * np.sum(mic * mic)))
    peak = int(np.argmax(scores))
    return (search - peak) / RATE, float(scores[peak])

    def output_end_at(self):
        """End of the last complete AEC block on the microphone sample clock."""
        return self.capture_until - len(self.pending) / (2 * RATE)


class CalibratedEcho(LocalVQEEcho):
    """Accept playback references without acquiring the inference lock."""

    def __init__(self, *args, on_event=None, calibrate=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.on_event = on_event
        self.on_far = None
        self.reference_lock = threading.Lock()
        self.pending_references = deque(maxlen=REFERENCE_QUEUE_BLOCKS)
        self.pending_stop = None
        self.dropped_references = 0
        self.calibrate = calibrate
        self.calibration_near = bytearray()
        self.calibration_far = bytearray()
        self.calibration_done = False
        self.calibration_shift = None
        self.base_delay = self.delay
        self.calibration_response = None

    def begin_playback(self, response_id):
        if self.calibrate:
            self.calibration_response = response_id
            self.reference.clear()
            self.reference_until = 0.
            self.delay = self.base_delay
            self.calibration_near.clear()
            self.calibration_far.clear()
            self.calibration_done = False
            self.calibration_shift = None
            self.processor.reset()

    def observe_reference(self, near, far, reset_clock):
        if self.calibration_done:
            return
        if reset_clock:
            self.calibration_near.clear()
            self.calibration_far.clear()
        self.calibration_near.extend(near.tobytes())
        self.calibration_far.extend(far.tobytes())
        if len(self.calibration_near) < 4 * RATE:
            return
        started = time.monotonic()
        lag, confidence = reference_lag(self.calibration_near, self.calibration_far)
        self.calibration_done = True
        if confidence >= 0.30:
            self.calibration_shift = lag
        if self.on_event is not None:
            self.on_event('aec.calibration_estimated', started, correlation=confidence,
                          delay_ms=None if self.calibration_shift is None else self.calibration_shift*1000,
                          duration_ms=(time.monotonic()-started)*1000)

    def add_reference(self, pcm, submitted_at, **details):
        with self.reference_lock:
            queued_at = time.monotonic()
            dropped = None
            if len(self.pending_references) == REFERENCE_QUEUE_BLOCKS:
                dropped = self.pending_references[0][3]
                self.dropped_references += 1
            self.pending_references.append((pcm, submitted_at, queued_at, details))
            dropped_count = self.dropped_references
        if self.on_event is not None:
            self.on_event('reference.queued', queued_at, submitted_at=submitted_at,
                          dropped_block=dropped, dropped_count=dropped_count, **details)

    def stop_reference(self, stopped_at):
        with self.reference_lock:
            self.pending_references.clear()
            self.pending_stop = stopped_at

    def process(self, pcm, received_at):
        with self.reference_lock:
            stopped_at = self.pending_stop
            self.pending_stop = None
            references = self.pending_references
            self.pending_references = deque(maxlen=REFERENCE_QUEUE_BLOCKS)
        if stopped_at is not None:
            super().stop_reference(stopped_at)
        if self.calibration_shift is not None:
            shift = self.calibration_shift
            self.calibration_shift = None
            self.processor.reset()
            self.reference = deque((start+shift, samples) for start, samples in self.reference)
            self.reference_until += shift
            self.delay += shift
            if self.on_event is not None:
                self.on_event('aec.calibration_applied', delay_ms=shift*1000)
        for reference, submitted_at, queued_at, details in references:
            if self.calibrate and details.get('response_id') != self.calibration_response:
                continue
            reference_start = super().add_reference(reference, submitted_at)
            if self.on_event is not None:
                self.on_event('reference.consumed', time.monotonic(), submitted_at=submitted_at,
                              queued_at=queued_at, reference_start=reference_start,
                              capture_received_at=received_at, **details)
        return super().process(pcm, received_at, trace=self.on_event, on_far=self.on_far,
                               observe=self.observe_reference if self.calibrate else None)

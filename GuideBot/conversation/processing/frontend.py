"""M260C processing policy, sample framing and stale-frame fences."""
import math
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

from .denoise import DPDFNet
from .reference import PlaybackEcho
from .localvqe import installation

MODEL = 'localvqe-v1.4-aec-200K-f32.gguf'
SMALL_GAP_SAMPLES = 1024  # 64 ms / four capture packets at 16 kHz
STOP_TAIL_S = .08
MAX_STOP_TRANSITION_S = .4


class AudioFrame(bytes):
    def __new__(cls, pcm, mode, epoch, token, gap_samples=0):
        obj = super().__new__(cls, pcm)
        obj.mode, obj.epoch, obj.token = mode, epoch, token
        obj.gap_samples = gap_samples
        return obj


class Frontend:
    """Return 20 ms listening frames or wake audio; never send cloud events."""
    modes = {'off', 'wake', 'listen', 'tour_playback'}

    def __init__(self, options, *, tour, wake, trace=None, record=None,
                 denoiser=None, echo=None, listen_denoiser=None, gain=None):
        self.options, self.tour, self.wake = options, tour, wake
        self.trace, self.record = trace, record
        self.denoise = denoiser if denoiser is not None else DPDFNet(Path(options['denoise_model']))
        self.listen_denoise = (listen_denoiser if listen_denoiser is not None else DPDFNet(Path(options['denoise_model']))) if options.get('listen_denoise', False) else None
        if self.listen_denoise is not None and listen_denoiser is None:
            self.listen_denoise.process(np.zeros(320, dtype='<i2'))
            self.listen_denoise.reset()
        self.agc = None
        if options.get('listen_agc', False):
            from .agc2 import AGC2
            self.agc = gain if gain is not None else AGC2()
        self.echo = (echo if echo is not None else PlaybackEcho(
            delay_ms=0, model=installation()/'models'/MODEL, threads=options.get('aec_threads', 1),
            on_event=trace, align_on_resume=options.get('question_after_stop', False))) if tour else None
        if self.echo is not None:
            self.echo.on_far = lambda pcm: self._record('aec-reference', pcm)
        self.state_lock = threading.Lock()
        self.interrupt_lookback = deque(maxlen=128)
        self.interrupt_input = None
        self.question_stop_at = None
        self.wake_end_at = None
        self.mode, self.epoch = 'off', 0
        self.key = self.wake_key = None
        self.pending = bytearray()
        self.listen_key = None
        self.listen_input = bytearray()
        self.listen_wake_input = bytearray()
        self.closed = False
        self.stats = {'listen_samples': 0, 'wake_samples': 0, 'aec_samples': 0,
                      'gap_filled_samples': 0, 'gap_resets': 0}

    def _record(self, name, pcm):
        if pcm and self.record:
            self.record(name, pcm)

    def set_mode(self, mode):
        if mode not in self.modes:
            raise ValueError('Unknown microphone mode: ' + str(mode))
        with self.state_lock:
            if mode != self.mode:
                self.interrupt_input = None
                self.question_stop_at = None
                self.mode = mode
                self.epoch += 1
            return self.epoch

    def snapshot(self):
        with self.state_lock:
            return self.mode, self.epoch

    def begin_interrupt_input(self, now, *, voice, token):
        with self.state_lock:
            previous_epoch = self.epoch
            cutoff = self.wake_end_at if voice and not self.options.get('question_after_stop') else None
            self.question_stop_at = None
            self.mode = 'listen'
            self.epoch += 1
            self.interrupt_input = (previous_epoch, token, cutoff, now + MAX_STOP_TRANSITION_S if token else now)

    def accepts_interrupt_packet(self, context, received_at):
        with self.state_lock:
            transition = self.interrupt_input
            return (transition is not None and context == (('tour_playback', transition[0]), transition[1])
                    and received_at <= transition[3])

    def current(self, frame, token=None):
        mode, epoch = self.snapshot()
        return (not self.closed and frame.mode == mode and frame.epoch == epoch
                and (mode != 'tour_playback' or frame.token == token))

    def reset_capture(self):
        with self.state_lock:
            self.epoch += 1
            if not self.options.get('question_after_stop'):
                self.interrupt_input = None
        self.interrupt_lookback.clear()
        self.key = None

    def add_reference(self, pcm, submitted_at, **details):
        if not self.closed and self.echo is not None and details.get('code') == 0:
            self.echo.add_reference(pcm, submitted_at, **details)

    def stop_playback(self, stopped_at, *, question=False):
        if not self.closed and self.echo is not None:
            self.echo.stop_reference(stopped_at)
            with self.state_lock:
                if self.interrupt_input is not None:
                    epoch, token, cutoff, deadline = self.interrupt_input
                    if question and self.options.get('question_after_stop'):
                        self.question_stop_at = stopped_at
                        deadline = stopped_at + STOP_TAIL_S
                    else:
                        deadline = min(deadline, stopped_at + STOP_TAIL_S)
                    self.interrupt_input = (epoch, token, cutoff, deadline)
            if self.trace:
                self.trace('frontend.playback_stopped', stopped_at=stopped_at)

    def advance_echo(self, pcm, received_at, *, gap_samples=0):
        """Advance only the continuous sidechain for stale queued capture."""
        if self.echo is None:
            return None
        if 0 < gap_samples <= SMALL_GAP_SAMPLES:
            self.advance_echo(bytes(gap_samples*2), received_at-len(pcm)/32000)
        elif gap_samples > SMALL_GAP_SAMPLES:
            self.echo.reset_timeline()
        result = self.echo.process(pcm, received_at)
        self.stats['aec_samples'] += len(result)//2
        self._record('microphone-aec', result)
        return result

    def process(self, pcm, received_at, token=None, *, gap_samples=0, defer_listen=None,
                preview_listen=None):
        with self.state_lock:
            mode, epoch = self.mode, self.epoch
            transition = self.interrupt_input
        key = (mode, epoch, token if mode == 'tour_playback' else None)
        lookback = b''
        lookback_boundaries = {}
        if key != self.key:
            self.denoise.reset()
            if transition is not None and transition[2] is not None and not gap_samples:
                old_epoch, old_token, cutoff, _ = transition
                history = []
                history_size = 0
                for entry_epoch, entry_token, end, block in self.interrupt_lookback:
                    if entry_epoch == old_epoch and entry_token == old_token and end > cutoff:
                        first_sample = max(0, len(block)//2 - round((end - cutoff) * 16000))
                        trimmed = block[first_sample*2:]
                        history.append(trimmed)
                        history_size += len(trimmed)
                        lookback_boundaries[end] = history_size
                lookback = b''.join(history)
                if self.trace:
                    self.trace('frontend.question_lookback', recovered_samples=len(lookback)//2)
            self.interrupt_lookback.clear()
            if self.echo is not None:
                if mode == 'tour_playback' and token is not None:
                    self.echo.begin_playback(token[1])
            self.key = key
            if self.trace:
                self.trace('frontend.mode', mode=mode, epoch=epoch, playback_token=token)
        raw = np.frombuffer(pcm, '<i2')
        prefix = []
        if gap_samples > 0:
            if gap_samples <= SMALL_GAP_SAMPLES:
                self.stats['gap_filled_samples'] += gap_samples
                # Insert exactly the missing input duration, advancing the
                # existing DSP/10ms framing state just like real silent PCM.
                prefix = self.process(bytes(gap_samples*2), received_at-len(pcm)/32000, token,
                                      defer_listen=defer_listen, preview_listen=preview_listen)
            else:
                self.stats['gap_resets'] += 1
                self.denoise.reset()
                if self.echo is not None:
                    self.echo.reset_timeline()
                if mode in {'wake', 'tour_playback'} or (mode == 'listen' and self.options.get('listen_wake')):
                    # Ordered with audio in the transport queue. Do not bump the
                    # mode epoch: preceding complete ASR jobs remain eligible.
                    prefix = [AudioFrame(b'', mode, epoch, token, gap_samples)]
        if mode == 'off' or (mode == 'tour_playback' and token is None):
            return []
        if mode == 'tour_playback':
            result = self.advance_echo(pcm, received_at)
            if (result and self.options.get('interrupt_buffer')
                    and not self.options.get('question_after_stop')):
                self.interrupt_lookback.append((epoch, token, received_at, result))
                if preview_listen is not None:
                    preview_listen(result, received_at, (epoch, token))
        elif mode == 'wake':
            result = self.denoise.process(raw).tobytes()
            self._record('microphone-denoise', result)
        else:
            if transition is not None:
                pcm_end_at = received_at
                if received_at <= transition[3]:
                    pcm = self.advance_echo(pcm, received_at) or b''
                    if pcm and self.options.get('question_after_stop'):
                        pcm_end_at = self.echo.output_end_at()
                if self.options.get('question_after_stop'):
                    with self.state_lock:
                        question_stop_at = self.question_stop_at if self.epoch == epoch else None
                    if question_stop_at is None or pcm_end_at <= question_stop_at:
                        return []
                    samples = len(pcm) // 2
                    trim = max(0, samples - math.floor((pcm_end_at - question_stop_at) * 16000 + 1e-6))
                    pcm = pcm[trim * 2:]
                    if not pcm:
                        return []
            reset = gap_samples > SMALL_GAP_SAMPLES
            if defer_listen is not None:
                defer_listen(pcm, received_at, epoch, reset, prefix, lookback, lookback_boundaries,
                             transition[:2] if transition else None)
                return []
            return prefix + list(self.process_listen(lookback + pcm, epoch, reset))
        if result:
            self._record('wake-input', result)
            self.stats['wake_samples'] += len(result)//2
            prefix.append(AudioFrame(result, mode, epoch, token))
        return prefix

    def process_listen(self, pcm, epoch, reset=False, *, timings=None, diagnostic=True):
        def measure(name, started):
            timings[name] = timings.get(name, 0.) + (time.monotonic() - started) * 1000

        if epoch != self.listen_key or reset:
            self.listen_key = epoch
            self.pending.clear()
            self.listen_input.clear()
            self.listen_wake_input.clear()
            if self.listen_denoise is not None:
                self.listen_denoise.reset()
        listen_wake = self.options.get('listen_wake')
        if listen_wake and self.listen_denoise is None:
            wake_pcm = (self.denoise.process(np.frombuffer(pcm, '<i2')).tobytes()
                        if self.options.get('listen_wake_denoise', True) else pcm)
            self.listen_wake_input.extend(wake_pcm)
            self._record('wake-input', wake_pcm)
        if self.listen_denoise is None and self.agc is None:
            self.pending.extend(pcm)
            yield from self._listen_frames(epoch, listen_wake)
            return
        # Keep the validated 20 ms framing across both lookback and live PCM.
        self.listen_input.extend(pcm)
        yield from self._listen_frames(epoch, listen_wake)
        while len(self.listen_input) >= 640:
            clean = bytes(self.listen_input[:640])
            del self.listen_input[:640]
            if self.listen_denoise is not None:
                started = time.monotonic()
                cpu = time.thread_time()
                clean = self.listen_denoise.process(np.frombuffer(clean, '<i2')).tobytes()
                if timings is not None:
                    measure('denoise', started)
                    timings['denoise_cpu'] = timings.get('denoise_cpu', 0.) + (time.thread_time() - cpu) * 1000
                started = time.monotonic()
                if diagnostic:
                    self._record('microphone-denoise', clean)
                if timings is not None:
                    measure('record', started)
                if listen_wake:
                    self.listen_wake_input.extend(clean)
                    self._record('wake-input', clean)
            if self.agc is not None:
                started = time.monotonic()
                clean = self.agc.process(clean)
                if timings is not None:
                    measure('agc', started)
                started = time.monotonic()
                if diagnostic:
                    self._record('microphone-agc', clean)
                if timings is not None:
                    measure('record', started)
            self.pending.extend(clean)
            yield from self._listen_frames(epoch, listen_wake)

    def _listen_frames(self, epoch, listen_wake):
        while len(self.pending) >= 640:
            frame = AudioFrame(bytes(self.pending[:640]), 'listen', epoch, None)
            del self.pending[:640]
            if listen_wake:
                frame.wake_pcm = bytes(self.listen_wake_input[:640])
                del self.listen_wake_input[:640]
            self.stats['listen_samples'] += 320
            yield frame

    def detect(self, frame, token=None):
        if frame.mode not in {'wake', 'tour_playback'} or not self.current(frame, token):
            return False
        key = frame.mode, frame.epoch, frame.token
        if self.wake_key != key:
            self.wake.reset()
            self.wake_key = key
        if frame.gap_samples:
            self.wake.discontinuity(frame.gap_samples)
        if self.trace:
            position = getattr(self.wake, 'input_position', None)
            self.trace('wake.input',
                       capture_seq=getattr(frame, 'capture_seq', None),
                       capture_received_at=getattr(frame, 'capture_received_at', None),
                       asr_sample_offset=position() if callable(position) else None,
                       samples=len(frame)//2, playback_token=frame.token)
        hit = self.wake.detect(frame)
        if hit and self.options.get('interrupt_buffer') and not self.options.get('question_after_stop'):
            matched_end = getattr(self.wake, 'matched_end_at', None)
            captured_at = getattr(frame, 'capture_received_at', None)
            self.wake_end_at = matched_end(captured_at) if matched_end else None
            if (self.wake_end_at is None and captured_at is not None
                    and self.options.get('recover_unstamped_wake')):
                self.wake_end_at = captured_at - 1.0
                if self.trace:
                    self.trace('frontend.question_lookback_fallback', seconds=1.0)
        return hit

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.wake.close()
        if self.agc is not None:
            self.agc.close()
            self.stats["agc"] = dict(self.agc.stats)
        if self.echo is not None:
            self.echo.close()
            self.stats['aec'] = dict(self.echo.stats)

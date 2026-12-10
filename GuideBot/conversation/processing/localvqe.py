"""LocalVQE C API and timestamped G1 reference adapter (16 kHz mono PCM16)."""

from collections import deque
import ctypes
import os
from pathlib import Path
import resource
import threading
import time

import numpy as np

RATE = 16000


def installation():
    shared = Path('/opt/localvqe')
    return Path(os.environ.get('LOCALVQE_HOME', shared if shared.is_dir() else
                Path.home()/'.local/share/guidebot/deps/LocalVQE'))


class Processor:
    def __init__(self, model=None, library=None, threads=None):
        root = installation()
        self.model = Path(model or os.environ.get('LOCALVQE_MODEL', root/'models/localvqe-v1.2-1.3M-f32.gguf'))
        threads = int(os.environ.get('LOCALVQE_THREADS', '2')) if threads is None else threads
        path = Path(library or os.environ.get('LOCALVQE_LIBRARY', root/'ggml/build/liblocalvqe.so'))
        if not path.is_file() or not self.model.is_file():
            raise RuntimeError(f'LocalVQE library/model missing: {path}; {self.model}')
        self.lib = ctypes.CDLL(str(path))
        handle = ctypes.c_size_t
        self.pointer = ctypes.POINTER(ctypes.c_int16)
        signatures = {
            'localvqe_options_new': ([], handle),
            'localvqe_options_free': ([handle], None),
            'localvqe_options_set_model_path': ([handle, ctypes.c_char_p], ctypes.c_int),
            'localvqe_options_set_threads': ([handle, ctypes.c_int], ctypes.c_int),
            'localvqe_new_with_options': ([handle], handle),
            'localvqe_free': ([handle], None),
            'localvqe_last_error': ([handle], ctypes.c_char_p),
            'localvqe_set_noise_gate': ([handle, ctypes.c_int, ctypes.c_float], ctypes.c_int),
            'localvqe_process_s16': ([handle, self.pointer, self.pointer, ctypes.c_int, self.pointer], ctypes.c_int),
            'localvqe_process_frame_s16': ([handle, self.pointer, self.pointer, ctypes.c_int, self.pointer], ctypes.c_int),
        }
        for name, (arguments, result) in signatures.items():
            function = getattr(self.lib, name)
            function.argtypes, function.restype = arguments, result
        self.context = 0
        options = self.lib.localvqe_options_new()
        if not options:
            raise RuntimeError('LocalVQE options allocation failed')
        try:
            if self.lib.localvqe_options_set_model_path(options, os.fsencode(self.model)):
                raise RuntimeError('LocalVQE rejected model path')
            if self.lib.localvqe_options_set_threads(options, threads):
                raise ValueError('LocalVQE threads must be 0..32')
            self.context = self.lib.localvqe_new_with_options(options)
        finally:
            self.lib.localvqe_options_free(options)
        if not self.context:
            raise RuntimeError('LocalVQE model initialization failed; see native loader output')
        if self.lib.localvqe_set_noise_gate(self.context, 0, -90.):
            self.close()
            raise RuntimeError('Could not disable LocalVQE output gate')

    def process(self, microphone, reference, streaming=False, on_native=None):
        if not self.context:
            raise RuntimeError('LocalVQE is closed')
        mic = np.ascontiguousarray(microphone, dtype='<i2')
        ref = np.ascontiguousarray(reference, dtype='<i2')
        if mic.ndim != 1 or ref.shape != mic.shape:
            raise ValueError('LocalVQE requires equal-length mono inputs')
        if (streaming and len(mic) != 256) or (not streaming and len(mic) < 512):
            raise ValueError('LocalVQE requires 256 samples per streaming hop or >=512 per clip')
        output = np.empty_like(mic)
        function = self.lib.localvqe_process_frame_s16 if streaming else self.lib.localvqe_process_s16
        if on_native is not None:
            usage_before = resource.getrusage(resource.RUSAGE_THREAD)
            process_before = time.process_time()
            started = time.monotonic()
            cpu_started = time.thread_time()
        code = function(self.context, mic.ctypes.data_as(self.pointer), ref.ctypes.data_as(self.pointer),
                        len(mic), output.ctypes.data_as(self.pointer))
        if on_native is not None:
            wall_ms = (time.monotonic()-started)*1000
            thread_cpu_ms = (time.thread_time()-cpu_started)*1000
            process_cpu_ms = (time.process_time()-process_before)*1000
            usage_after = resource.getrusage(resource.RUSAGE_THREAD)
            on_native(started, wall_ms, thread_cpu_ms, code,
                      native_thread_id=threading.get_native_id(),
                      process_cpu_ms=process_cpu_ms,
                      voluntary_switches=usage_after.ru_nvcsw-usage_before.ru_nvcsw,
                      involuntary_switches=usage_after.ru_nivcsw-usage_before.ru_nivcsw,
                      minor_faults=usage_after.ru_minflt-usage_before.ru_minflt,
                      major_faults=usage_after.ru_majflt-usage_before.ru_majflt)
        if code:
            message = self.lib.localvqe_last_error(self.context)
            raise RuntimeError(f'LocalVQE processing failed ({code}): {message.decode() if message else "unknown"}')
        return output

    def close(self):
        if self.context:
            self.lib.localvqe_free(self.context)
            self.context = 0

    def reset(self):
        reset = self.lib.localvqe_reset
        reset.argtypes = [ctypes.c_size_t]
        reset.restype = None
        reset(self.context)


class LocalVQEEcho:
    frame_samples = 256

    def __init__(self, delay_ms=0, model=None, *, threads=None):
        if not 0 <= delay_ms <= 1000:
            raise ValueError('Reference delay must be 0..1000 ms')
        self.processor = Processor(model=model) if threads is None else Processor(model=model, threads=threads)
        self.delay = delay_ms/1000
        self.lock = threading.Lock()
        self.process_lock = threading.Lock()
        self.closed = False
        self.reference = deque()
        self.reference_until = 0.
        self.capture_until = None
        self.pending = bytearray()
        self.stats = {'frames': 0, 'reference_frames': 0, 'input_energy': 0., 'output_energy': 0.,
                      'processing_seconds': 0., 'max_hop_ms': 0., 'backend': 'LocalVQE',
                      'model': str(self.processor.model), 'timeline_resets': 0, 'slow_hops': 0}

    def add_reference(self, pcm, submitted_at, *, timing=None):
        with self.lock:
            start = max(submitted_at+self.delay, self.reference_until)
            samples = np.frombuffer(pcm, dtype='<i2').copy()
            if timing is not None:
                timing.update(queued_at=time.monotonic(), previous_reference_until=self.reference_until,
                              capture_until=self.capture_until,
                              late_ms=max(0., (self.capture_until - start) * 1000)
                              if self.capture_until is not None else 0.)
            self.reference.append((start, samples))
            self.reference_until = start+len(samples)/RATE
            if timing is not None:
                timing['reference_until'] = self.reference_until
            while self.reference and self.reference[0][0] < submitted_at-4:
                self.reference.popleft()
            return start

    def stop_reference(self, stopped_at):
        with self.lock:
            self.reference = deque((start, samples[:min(len(samples), max(0, round((stopped_at-start)*RATE)))])
                                   for start, samples in self.reference if start < stopped_at)
            self.reference_until = stopped_at

    def process(self, pcm, received_at, *, trace=None, on_far=None, observe=None):
        with self.process_lock:
            if self.closed:
                raise RuntimeError('LocalVQE is closed')
            return self._process(pcm, received_at, trace=trace, on_far=on_far, observe=observe)

    def _process(self, pcm, received_at, *, trace=None, on_far=None, observe=None):
        lock_requested = time.monotonic()
        with self.lock:
            lock_acquired = time.monotonic()
            observed = received_at-len(pcm)/(2*RATE)
            clock_error = None if self.capture_until is None else observed-self.capture_until
            reset_clock = clock_error is None or abs(clock_error) > .25
            if reset_clock:
                self.capture_until = observed
                self.pending.clear()
            # Keep a continuous sample clock between discontinuities. Packet
            # arrival jitter must not shift the reference by samples every hop.
            start = self.capture_until-len(self.pending)/(2*RATE)
            self.capture_until += len(pcm)/(2*RATE)
            self.pending.extend(pcm)
            size = len(self.pending)//512*512
            recorded = np.frombuffer(bytes(self.pending[:size]), dtype='<i2')
            del self.pending[:size]
            far = np.zeros(len(recorded), dtype='<i2')
            for ref_start, samples in self.reference:
                offset = round((ref_start-start)*RATE)
                left, right = max(0, offset), min(len(recorded), offset+len(samples))
                if left < right:
                    far[left:right] = samples[left-offset:right-offset]
            while self.reference and self.reference[0][0]+len(self.reference[0][1])/RATE < start-1:
                self.reference.popleft()
        output = []
        if trace is not None:
            trace('aec.input', lock_requested, lock_wait_ms=(lock_acquired-lock_requested)*1000,
                  received_at=received_at, capture_start=start, clock_error_s=clock_error,
                  clock_reset=reset_clock, samples=len(recorded),
                  reference_samples=int(np.count_nonzero(far)), reference_blocks=len(self.reference))
        if on_far is not None:
            on_far(far.tobytes())
        if observe is not None:
            observe(recorded, far, reset_clock)

        def native(at, wall_ms, thread_cpu_ms, code, **details):
            trace('aec.native', at, wall_ms=wall_ms, thread_cpu_ms=thread_cpu_ms, code=code, **details)

        for offset in range(0, len(recorded), 256):
            near, ref = recorded[offset:offset+256], far[offset:offset+256]
            began = time.monotonic()
            if trace is None:
                result = self.processor.process(near, ref, streaming=True)
            else:
                result = self.processor.process(near, ref, streaming=True, on_native=native)
            elapsed = time.monotonic()-began
            self.stats['processing_seconds'] += elapsed
            self.stats['max_hop_ms'] = max(self.stats['max_hop_ms'], elapsed*1000)
            self.stats['frames'] += 1
            self.stats['slow_hops'] += int(elapsed > .016)
            if np.any(ref):
                self.stats['reference_frames'] += 1
                self.stats['input_energy'] += float(np.sum(near.astype(float)**2))
                self.stats['output_energy'] += float(np.sum(result.astype(float)**2))
            output.append(result.tobytes())
        return b''.join(output)

    def discard_pending(self):
        """Do not carry a partial microphone hop across processing modes."""
        with self.process_lock:
            with self.lock:
                self.pending.clear()
                self.capture_until = None

    def reset_timeline(self):
        with self.process_lock:
            if self.closed:
                return
            self.processor.reset()
            self.stats['timeline_resets'] += 1
            with self.lock:
                self.pending.clear()
                self.capture_until = None

    def close(self):
        with self.process_lock:
            if not self.closed:
                self.closed = True
                self.processor.close()

import ctypes
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
import wave
from ctypes.util import find_library
from pathlib import Path

import numpy as np
from scipy.signal import correlate

from .array import RATE, pcm16


FRAME = 160


class Speex:
    def __init__(self, echo=False):
        library = find_library('speexdsp')
        if library is None:
            raise ValueError('音频处理需要系统库 libspeexdsp1。')
        lib = ctypes.CDLL(library)
        state = ctypes.c_void_p
        self.pointer = ctypes.POINTER(ctypes.c_int16)
        if echo:
            initialize = lib.speex_echo_state_init
            self.destroy = lib.speex_echo_state_destroy
            self.run = lib.speex_echo_cancellation
            self.run.argtypes = [state, self.pointer, self.pointer, self.pointer]
            self.run.restype = None
            control = lib.speex_echo_ctl
            settings = [(24, RATE)]
        else:
            initialize = lib.speex_preprocess_state_init
            self.destroy = lib.speex_preprocess_state_destroy
            self.run = lib.speex_preprocess_run
            self.run.argtypes = [state, self.pointer]
            self.run.restype = ctypes.c_int
            control = lib.speex_preprocess_ctl
            settings = [(0, 1), (2, 0), (18, -18)]
        initialize.argtypes = [ctypes.c_int, ctypes.c_int]
        initialize.restype = state
        self.destroy.argtypes = [state]
        self.destroy.restype = None
        control.argtypes = [state, ctypes.c_int, ctypes.c_void_p]
        control.restype = ctypes.c_int
        self.state = initialize(FRAME, RATE // 4 if echo else RATE)
        if not self.state:
            raise ValueError('SpeexDSP 初始化失败。')
        for request, value in settings:
            if control(self.state, request, ctypes.byref(ctypes.c_int(value))):
                self.close()
                raise ValueError(f'SpeexDSP 拒绝设置 {request}。')

    def close(self):
        if self.state:
            self.destroy(self.state)
            self.state = None

    def process(self, samples, reference=None):
        output = samples.copy()
        for start in range(0, len(samples), FRAME):
            end = start + FRAME
            target = output[start:end].ctypes.data_as(self.pointer)
            if reference is None:
                self.run(self.state, target)
            else:
                self.run(self.state, samples[start:end].ctypes.data_as(self.pointer),
                         reference[start:end].ctypes.data_as(self.pointer), target)
        return output


def save_wave(path, samples):
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((1 if samples.ndim == 1 else samples.shape[1], 2, RATE, 0, 'NONE', 'not compressed'))
        audio.writeframes(np.asarray(samples, dtype='<i2').tobytes())


def decode_reference(source, directory, *, channels=1):
    path = directory / 'playback-reference.wav'
    subprocess.run([
        'gst-launch-1.0', '-q', 'filesrc', f'location={Path(source).resolve()}', '!', 'decodebin',
        '!', 'audioconvert', '!', 'audioresample', '!', f'audio/x-raw,format=S16LE,rate=16000,channels={channels}',
        '!', 'wavenc', '!', 'filesink', f'location={path}',
    ], check=True)
    with wave.open(str(path), 'rb') as audio:
        samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2')
    if not len(samples) or not np.any(samples):
        raise ValueError('播放参考音频为空或全静音。')
    return path, samples


class Playback:
    def __init__(self, samples, interface, volume=50, *, loop=False, reference_sink=None):
        self.samples = samples
        self.interface = interface
        self.volume = volume
        self.started_at = None
        self.loop = loop
        self.reference_sink = reference_sink
        self.restart = threading.Event()
        self.paused = threading.Event()
        self.stop = threading.Event()
        self.error = None
        self.thread = threading.Thread(target=self.play, daemon=True)

    def play(self):
        if self.volume == 0:
            return
        try:
            self.play_robot()
        except Exception as error:
            self.error = error

    def play_robot(self):
        from GuideBot.robot.audio.runtime import load_audio_sdk

        initialize, client_class = load_audio_sdk()
        initialize(0, self.interface)
        client = client_class()
        client.SetTimeout(2)
        client.Init()
        code, settings = client.GetVolume()
        if code or not isinstance(settings, dict) or type(settings.get('volume')) is not int:
            raise RuntimeError(f'无法读取机器人扬声器音量，状态码 {code}。')
        original_volume = settings['volume']
        app_name = 'm260c-aec-test'
        code = client.SetVolume(self.volume)
        if code:
            raise RuntimeError(f'无法设置机器人扬声器音量，状态码 {code}。')
        try:
            while not self.stop.is_set():
                self.restart.clear()
                stream_id = uuid.uuid4().hex
                for start in range(0, len(self.samples), RATE // 5):
                    if self.stop.is_set() or self.restart.is_set():
                        break
                    chunk = self.samples[start:start + RATE // 5]
                    deadline = time.monotonic() + len(chunk) / RATE
                    if start == 0:
                        self.started_at = time.monotonic()
                        self.paused.clear()
                    code, _ = client.PlayStream(app_name, stream_id, chunk.tobytes())
                    if code:
                        raise RuntimeError(f'机器人 PlayStream 失败，状态码 {code}。')
                    if self.reference_sink is not None:
                        self.reference_sink(chunk)
                    self.restart.wait(max(0, deadline - time.monotonic()))
                if self.stop.is_set():
                    break
                if not self.loop:
                    self.stop.wait(0.4)
                    break
                if not self.restart.is_set():
                    self.restart.wait(0.4)
                code = client.PlayStop(app_name)
                if code:
                    raise RuntimeError(f'机器人 PlayStop 失败，状态码 {code}。')
                self.started_at = None
                if self.restart.is_set() and self.stop.wait(3):
                    break
        finally:
            try:
                client.PlayStop(app_name)
            finally:
                code = client.SetVolume(original_volume)
                if code:
                    raise RuntimeError(f'无法恢复机器人扬声器音量，状态码 {code}。')


def align_echo_reference(near, playback, onset):
    probe = playback[:min(len(playback), RATE * 2)].astype(float)
    probe -= probe.mean()
    start = max(0, onset - RATE // 4)
    stop = min(len(near), onset + RATE * 3 + len(probe))
    region = near[start:stop].astype(float)
    if len(region) < len(probe) or not np.any(probe):
        raise ValueError('录音太短，无法对齐播放参考。')
    region = region.reshape(len(region), -1)
    correlation = correlate(region, probe[:, None], mode='valid', method='fft')
    energy = np.vstack((np.zeros(region.shape[1]), np.cumsum(region ** 2, axis=0)))
    energy = energy[len(probe):] - energy[:-len(probe)]
    scores = np.abs(correlation) / np.sqrt(np.maximum(energy, 1) * np.sum(probe ** 2))
    best, channel = np.unravel_index(np.argmax(scores), scores.shape)
    score = scores[best, channel]
    if score < 0.08:
        raise ValueError(f'未找到可靠的回声参考，相关系数 {score:.2f}。')
    delay = max(0, start + best - RATE // 100)
    reference = np.zeros(len(near), dtype='<i2')
    count = min(len(playback), len(reference) - delay)
    reference[delay:delay + count] = playback[:count]
    print(f'回声对齐偏移 {(start + best - onset) * 1000 / RATE:.0f} ms，相关系数 {score:.2f}', flush=True)
    return reference


def cancel_echo(near, reference):
    canceller = Speex(echo=True)
    try:
        output = canceller.process(pcm16(near), pcm16(reference))
    finally:
        canceller.close()
    return output


LOCALVQE_MODELS = {
    'v1.2': 'localvqe-v1.2-1.3M-f32.gguf',
    'v1.3': 'localvqe-v1.3-4.8M-f32.gguf',
    'v1.4': 'localvqe-v1.4-aec-200K-f32.gguf',
}


def localvqe_echo(near, reference, version):
    from GuideBot.conversation.processing.localvqe import LocalVQEEcho, Processor, installation

    hop = LocalVQEEcho.frame_samples
    padding = -len(near) % hop
    microphone = np.pad(near, (0, padding))
    reference = np.pad(reference, (0, padding))
    output = np.empty_like(microphone)
    processor = Processor(model=installation() / 'models' / LOCALVQE_MODELS[version])
    try:
        for start in range(0, len(microphone), hop):
            frame = slice(start, start + hop)
            output[frame] = processor.process(microphone[frame], reference[frame], streaming=True)
    finally:
        processor.close()
    return output[:len(near)]


@contextmanager
def parallel_processor(channel_count, threads=1, *, postprocess=True):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import ExitStack

    from GuideBot.conversation.processing.agc2 import AGC2
    from GuideBot.conversation.processing.localvqe import Processor, installation

    with ExitStack() as stack:
        processors = []
        for _ in range(channel_count):
            processor = Processor(model=installation() / 'models' / LOCALVQE_MODELS['v1.4'], threads=threads)
            stack.callback(processor.close)
            processors.append(processor)
        if not postprocess:
            if channel_count != 1:
                raise ValueError('Direct AEC requires a single channel.')
            yield lambda microphones, reference: processors[0].process(
                microphones[:, 0], reference, streaming=True)
            return
        denoiser = Speex()
        stack.callback(denoiser.close)
        agc = AGC2()
        stack.callback(agc.close)
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=channel_count))
        pending = np.empty(0, dtype='<i2')

        def process(microphones, reference):
            nonlocal pending
            if microphones is None:
                count = len(pending)
                complete = np.pad(pending, (0, -count % FRAME))
                pending = pending[:0]
                mixed = pending
            else:
                def cancel(channel):
                    return processors[channel].process(microphones[:, channel], reference,
                                                       streaming=True)

                mixed = pcm16(np.mean(list(pool.map(cancel, range(channel_count))), axis=0))
                samples = np.concatenate((pending, mixed))
                count = len(samples) // FRAME * FRAME
                complete, pending = samples[:count], samples[count:]
            filtered = denoiser.process(complete)
            adjusted = np.frombuffer(agc.process(filtered.tobytes()), dtype='<i2')
            return mixed, filtered[:count], adjusted[:count]

        yield process


def parallel_localvqe_mix(microphones, reference, on_hop=None, *, threads=1):
    from GuideBot.conversation.processing.localvqe import LocalVQEEcho

    hop = LocalVQEEcho.frame_samples
    length = len(reference)
    padding = -length % hop
    microphones = np.pad(microphones, ((0, padding), (0, 0)))
    reference = np.pad(reference, (0, padding))
    outputs = []
    with parallel_processor(microphones.shape[1], threads=threads) as process:
        for start in range(0, len(reference), hop):
            frame = slice(start, start + hop)
            if on_hop is not None:
                on_hop(start, None)
            begin = time.perf_counter()
            outputs.append(process(microphones[frame], reference[frame]))
            if on_hop is not None:
                on_hop(start, time.perf_counter() - begin)
        outputs.append(process(None, None))
    return tuple(np.concatenate(track)[:length] for track in zip(*outputs))

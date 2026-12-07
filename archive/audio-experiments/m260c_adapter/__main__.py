import argparse
import json
import math
import os
import signal
import subprocess
import tempfile
import time
import wave
from contextlib import ExitStack
from pathlib import Path
from queue import Empty

import numpy as np

from tools.test_m260c import beam_responses, capture_command, control_device, send_frame, serial_frames, wait_for_enter

from .asr_wake import ASRWakeDetector
from .array import CircularArray, MIC_COUNT, PCM_CHANNELS, RATE, pcm16
from .calibration import channel_mapping, tap_peaks
from .compare import record_comparison
from .dashboard import Dashboard
from .device import open_device
from .mvdr import LCMVBeam, MVDRBeam, SuperdirectiveBeam
from .effects import (
    LOCALVQE_MODELS, Playback, Speex, cancel_echo, decode_reference,
    localvqe_echo, save_wave,
)
from .realtime import capture_parallel
from .wake import KEYWORD, KEYWORD_PATH, MODEL, WakeDetector, WakeTestDetector


BLOCK = 640
LOCALIZATION_WINDOW = BLOCK * 4
MODES = {
    'localize': '声源定位', 'beam': '固定波束成形（MVDR）',
    'superdirective': '固定波束成形（超指向）', 'dynamic': '动态波束成形',
    'lcmv': '固定波束成形（LCMV）',
    'compare-mics': '双麦录音与转写对比',
    'factory-beam0': '原厂 Beam 0',
    'factory-wake': '小创小创 · 原厂唤醒测试',
    'wake-tone': '小创小创 · 降噪唤醒测试',
    'asr-replay': '小创 · ASR 热词重播（ch0）',
    'wake-replay': '小创小创 · AEC 唤醒重播（ch0，1 线程）',
    'parallel-aec': 'LocalVQE v1.4 203K 六路并行＋降噪＋AGC',
    'aec': '六路回声消除（单声道输出）', 'dynamic-aec': '动态波束成形与回声消除',
}
FIXED_BEAMS = {'beam': MVDRBeam, 'superdirective': SuperdirectiveBeam, 'lcmv': LCMVBeam}


def blocks(device, frames=BLOCK):
    pending = bytearray()
    size = frames * PCM_CHANNELS * 2
    for payload in device.audio():
        pending.extend(payload)
        while len(pending) >= size:
            block = bytes(pending[:size])
            del pending[:size]
            yield np.frombuffer(block, dtype='<i2').reshape(frames, PCM_CHANNELS)


class SourceTracker:
    def __init__(self, array):
        self.array = array
        self.window = np.empty((0, MIC_COUNT), dtype='<i2')
        self.source = None
        self.candidates = []
        self.scores = []
        self.last_detection = 0

    def update(self, microphones, offset):
        self.window = np.vstack((self.window, microphones))[-LOCALIZATION_WINDOW:]
        if len(self.window) == LOCALIZATION_WINDOW and offset % (BLOCK * 3) == 0:
            self.candidates, self.scores = self.array.scan_sources(self.window)
            if self.candidates:
                self.source = self.candidates[0]
                self.last_detection = offset
            elif offset - self.last_detection >= RATE:
                self.source = None
        return self.source


def combine_echo_channels(microphones, args, dashboard):
    if args.mode == 'aec':
        return pcm16(microphones.mean(axis=1)), []

    array = CircularArray(args.zero_offset, not args.counterclockwise)
    tracker = SourceTracker(array)
    output = np.empty(len(microphones), dtype='<i2')
    timeline = []
    for offset in range(0, len(microphones), BLOCK):
        frame = slice(offset, offset + BLOCK)
        block = microphones[frame]
        steering = tracker.update(block, offset)
        output[frame] = pcm16(array.steer(block, steering))
        candidates = tracker.candidates
        entry = [offset / RATE, candidates[0] if candidates else None,
                 steering, candidates[1:], tracker.scores]
        if not timeline or timeline[-1][1:] != entry[1:]:
            timeline.append(entry)
        dashboard.current = entry
    return output, timeline


def track(device, args, raw, beam, player, wake_detector, dashboard):
    array = CircularArray(args.zero_offset, not args.counterclockwise)
    beam_type = FIXED_BEAMS.get(args.mode)
    beam_angles = (args.angle, args.null_angle) if args.mode == 'lcmv' else (args.angle,)
    fixed_beam = beam_type(array, *beam_angles) if beam_type is not None else None
    tracker = SourceTracker(array)
    active = wake_detector is None
    samples_written = 0
    onset = None
    capture_start = None
    for block in blocks(device):
        if capture_start is None:
            capture_start = time.monotonic() - BLOCK / RATE
        if dashboard.stop.is_set():
            break
        raw.writeframesraw(block.tobytes())
        microphones = block[:, args.channel_order]
        if args.aec:
            steering = None
            signal = pcm16(microphones.mean(axis=1))
        else:
            source = tracker.update(microphones, samples_written)
            steering = args.angle if fixed_beam is not None else source
        if args.mode == 'localize':
            steering = None
            signal = microphones[:, 0]
        elif fixed_beam is not None:
            signal = pcm16(fixed_beam.process(microphones))
        elif not args.aec:
            signal = pcm16(array.steer(microphones, steering))
        if not active and wake_detector.detect(signal):
            active = True
        dashboard.status = '正在采集' if active else f'等待本地唤醒词「{KEYWORD}」'
        candidates, scores = tracker.candidates, tracker.scores
        dashboard.update(samples_written / RATE, candidates[0] if active and candidates else None,
                         steering if active else None, candidates[1:] if active else [],
                         scores if active else [])
        beam.writeframesraw(signal.tobytes())
        samples_written += BLOCK
        if player is not None and onset is None and samples_written >= RATE // 2:
            onset = samples_written
            player.thread.start()
        if player is not None and player.error is not None:
            raise ValueError(f'播放失败，{player.error}')
        if args.seconds is not None and samples_written >= args.seconds * RATE:
            break
    return capture_start


def record_factory_beam(args, dashboard, directory):
    path = directory / 'factory-beam0.wav'
    capture = os.environ.get('M260C_CAPTURE_DEVICE', 'hw:CARD=L6Microphone,DEV=0')
    duration = args.seconds or 10
    dashboard.status = '正在选择原厂 Beam 0'
    with open(control_device(args.serial), 'r+b', buffering=0) as port:
        buffer = bytearray()
        beam_responses(port, buffer, set(), 0.75, listen_for_handshake=True)
        if dashboard.stop.is_set():
            return
        send_frame(port, 5, 1, b'{"type":"manual_wakeup","content":{"beam":0}}')
        beam_responses(port, buffer, {1}, 2, label='原厂 Beam 0')
    if dashboard.stop.is_set():
        return
    command = capture_command(capture, duration, str(path))
    command[1:1] = ['-q']
    with subprocess.Popen(command, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL) as recorder:
        started = time.monotonic()
        dashboard.status = '正在录制原厂 Beam 0'
        try:
            while recorder.poll() is None and not dashboard.stop.wait(0.1):
                elapsed = time.monotonic() - started
                dashboard.update(min(elapsed, duration), None, None)
        finally:
            if recorder.poll() is None:
                recorder.send_signal(signal.SIGINT)
            try:
                _, error = recorder.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                recorder.kill()
                recorder.communicate()
                raise ValueError('原厂录音进程停止超时。')
        if recorder.returncode and not dashboard.stop.is_set():
            raise ValueError(f'USB 录音失败，{error.decode(errors="replace").strip()}')
    if not path.exists():
        return
    with wave.open(str(path), 'rb') as audio:
        samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2')
    if not len(samples):
        return

    dashboard.save(directory, [(path.name, '原厂 Beam 0 USB 输出')], MODES[args.mode])



def wake_tone():
    samples = np.arange(RATE * 120 // 1000)
    envelope = np.minimum(1, np.minimum(samples, samples[::-1]) / (RATE * 0.01))
    return pcm16(24000 * envelope * np.sin(2 * np.pi * 880 * samples / RATE))


def run_factory_wake(args, dashboard):
    duration = args.seconds or 60
    player = None
    hits = 0
    dashboard.status = '正在设置原厂唤醒词「小创小创」'
    with open(control_device(args.serial), 'r+b', buffering=0) as port:
        buffer = bytearray()
        beam_responses(port, buffer, set(), 1.5, listen_for_handshake=True)
        if dashboard.stop.is_set():
            return
        payload = json.dumps({
            'type': 'wakeup_keywords',
            'content': {'keyword': '小创小创', 'threshold': '900'},
        }, ensure_ascii=False).encode('utf-8')
        send_frame(port, 5, 120, payload)
        beam_responses(port, buffer, {120}, 8, label='原厂唤醒词设置')
        started = time.monotonic()
        dashboard.status = '请说「小创小创」 · 原厂已识别 0 次'
        try:
            while not dashboard.stop.is_set() and time.monotonic() - started < duration:
                for kind, message_id, payload in serial_frames(port, buffer, 0.2):
                    if dashboard.stop.is_set():
                        break
                    if kind == 1:
                        send_frame(port, 255, message_id, payload)
                    elif kind == 4:
                        event = json.loads(payload)
                        if event.get('type') != 'aiui_event':
                            continue
                        hits += 1
                        dashboard.status = f'原厂已识别「小创小创」 · {hits} 次'
                        print(f'原厂唤醒事件 #{hits} {event}', flush=True)
                        if player is None or not player.thread.is_alive():
                            if player is not None and player.error is not None:
                                raise RuntimeError(f'提示音播放失败，{player.error}')
                            player = Playback(wake_tone(), args.robot_interface)
                            player.thread.start()
                dashboard.update(min(time.monotonic() - started, duration), None, None)
                if player is not None and player.error is not None:
                    raise RuntimeError(f'提示音播放失败，{player.error}')
        finally:
            if player is not None:
                player.thread.join()
    if player is not None and player.error is not None:
        raise RuntimeError(f'提示音播放失败，{player.error}')
    return f'原厂唤醒测试结束 · 共识别 {hits} 次'


def run_wake_tone(args, dashboard, detector):
    tone = wake_tone()
    duration = args.seconds or 60
    directory = Path(tempfile.mkdtemp(prefix='m260c-wake-', dir=args.output_dir))
    tracks = [('raw-mix.wav', '六麦混音'), ('denoised.wav', 'SpeexDSP 降噪后')]
    denoiser = Speex()
    player = None
    hits = 0

    def detect(filtered):
        nonlocal hits, player
        if detector.detect(filtered):
            detector.reset()
            hits += 1
            if player is None or not player.thread.is_alive():
                player = Playback(tone, args.robot_interface, volume=100)
                player.thread.start()

    dashboard.status = '正在开启六麦采集'
    try:
        with ExitStack() as stack:
            files = []
            for name, _ in tracks:
                audio = stack.enter_context(wave.open(str(directory / name), 'wb'))
                audio.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
                files.append(audio)
            device = stack.enter_context(open_device(args.serial, args.data_serial))
            device.set_raw_audio(True)
            try:
                for index, block in enumerate(blocks(device, 320), 1):
                    if dashboard.stop.is_set():
                        break
                    if player is not None and player.error is not None:
                        raise RuntimeError(f'提示音播放失败，{player.error}')
                    mixed = pcm16(block[:, args.channel_order].mean(axis=1))
                    filtered = denoiser.process(mixed)
                    for audio, samples in zip(files, (mixed, filtered)):
                        audio.writeframesraw(samples.tobytes())
                    detect(filtered)
                    dashboard.update(index / 50, None, None)
                    dashboard.status = f'请说「小创小创」 · 已识别 {hits} 次'
                    if index >= duration * 50:
                        break
            finally:
                device.set_raw_audio(False)
            if dashboard.timeline:
                silence = np.zeros(RATE, dtype='<i2')
                detect(silence)
    finally:
        denoiser.close()
        if player is not None:
            player.thread.join()
        if dashboard.timeline:
            dashboard.save(directory, tracks, f'小创小创 · 唤醒测试 · 识别 {hits} 次')
    if player is not None and player.error is not None:
        raise RuntimeError(f'提示音播放失败，{player.error}')
    return f'唤醒测试结束 · 共识别 {hits} 次'


def run(args, dashboard):
    if args.mode == 'factory-wake':
        return run_factory_wake(args, dashboard)
    with ExitStack() as stack:
        wake_detector = None
        if args.mode == 'asr-replay':
            dashboard.status = '正在加载并预热本地热词 ASR'
            wake_detector = ASRWakeDetector(Path.home() / '.local/share/guidebot/deps/SeACo')
            stack.callback(wake_detector.close)
        elif args.wake or args.mode in ('wake-replay', 'wake-tone'):
            trial = args.mode in ('wake-tone', 'wake-replay')
            threshold = args.wake_threshold if args.wake_threshold is not None else (0.02 if trial else 0.25)
            if trial:
                frame_samples = 256 if args.mode == 'wake-replay' else RATE // 50
                wake_detector = WakeTestDetector(args.wake_model, args.wake_words, threshold,
                                                 frame_samples=frame_samples)
            else:
                wake_detector = WakeDetector(args.wake_model, args.wake_words, threshold)
            stack.callback(wake_detector.close)
        if args.mode == 'wake-tone':
            return run_wake_tone(args, dashboard, wake_detector)
        return run_capture(args, dashboard, wake_detector)


def run_capture(args, dashboard, wake_detector):
    directory = Path(tempfile.mkdtemp(prefix='m260c-adapter-', dir=args.output_dir))
    print(f'录音目录 {directory}', flush=True)
    if args.mode == 'compare-mics':
        record_comparison(args, dashboard, directory, blocks)
        return
    if args.mode == 'factory-beam0':
        record_factory_beam(args, dashboard, directory)
        return
    if args.aec:
        beam_path = directory / 'raw-mix.wav'
        tracks = [(beam_path.name, 'AEC 前六路平均')]
    elif args.mode == 'localize':
        beam_path = directory / 'ch0.wav'
        tracks = [(beam_path.name, '单麦输入')]
    else:
        beam_path = directory / 'beam.wav'
        tracks = [(beam_path.name, '波束输出')]
    track_timelines = {}
    player = None
    if args.aec:
        _, reference = decode_reference(args.play, directory)
        loop = args.mode in ('wake-replay', 'asr-replay')
        if loop:
            args.seconds = args.seconds or 60
        else:
            minimum = math.ceil(len(reference) / RATE + 4)
            if args.seconds is not None and args.seconds < minimum:
                raise ValueError(f'此播放素材至少需要 --seconds {minimum}。')
            args.seconds = args.seconds or minimum
        player = Playback(reference, args.robot_interface, args.speaker_volume, loop=loop)

    if args.mode in ('parallel-aec', 'wake-replay', 'asr-replay'):
        capture_parallel(args, dashboard, directory, player, blocks, wake_detector)
        return

    interrupted = False
    capture_start = None
    if dashboard.stop.is_set():
        return
    with ExitStack() as stack:
        device = stack.enter_context(open_device(args.serial, args.data_serial))
        raw = stack.enter_context(wave.open(str(directory / 'raw-8ch.wav'), 'wb'))
        raw.setparams((PCM_CHANNELS, 2, RATE, 0, 'NONE', 'not compressed'))
        beam = stack.enter_context(wave.open(str(beam_path), 'wb'))
        beam.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        try:
            device.set_raw_audio(True)
            capture_start = track(device, args, raw, beam, player, wake_detector, dashboard)
        except KeyboardInterrupt:
            interrupted = True
        finally:
            if player is not None:
                player.stop.set()
            try:
                device.set_raw_audio(False)
            except (OSError, ValueError) as error:
                print(f'停止原始流时出错，{error}', flush=True)
            finally:
                if player is not None and player.thread.ident is not None:
                    player.thread.join(5)
    try:
        with wave.open(str(beam_path), 'rb') as audio:
            near = np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2')
        result = near
        if player is not None and not interrupted and capture_start is not None and player.thread.ident is not None:
            if player.error is not None:
                raise ValueError(f'播放失败，{player.error}')
            with wave.open(str(directory / 'raw-8ch.wav'), 'rb') as audio:
                raw_pcm = np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2')
            microphones = raw_pcm.reshape(-1, PCM_CHANNELS)[:, args.channel_order]
            aligned = np.zeros(len(microphones), dtype='<i2')
            if player.started_at is not None:
                start = max(0, round((player.started_at - capture_start + args.reference_delay_ms / 1000) * RATE))
                count = min(len(reference), max(0, len(aligned) - start))
                aligned[start:start + count] = reference[:count]
            save_wave(directory / 'aec-reference.wav', aligned)
            if args.echo_backend == 'localvqe':
                for version in LOCALVQE_MODELS:
                    dashboard.status = f'正在处理六路 LocalVQE {version}'
                    channels = np.empty_like(microphones)
                    for channel in range(MIC_COUNT):
                        channels[:, channel] = localvqe_echo(microphones[:, channel], aligned, version)
                    enhanced, timeline = combine_echo_channels(channels, args, dashboard)
                    filename = f'localvqe-{version}.wav'
                    save_wave(directory / filename, enhanced)
                    tracks.append((filename, f'LocalVQE {version}'))
                    track_timelines[filename] = timeline
                    if args.denoise:
                        denoiser = Speex()
                        try:
                            filename = f'localvqe-{version}-denoised.wav'
                            save_wave(directory / filename, denoiser.process(enhanced))
                        finally:
                            denoiser.close()
                        tracks.append((filename, f'LocalVQE {version} ＋额外降噪'))
                        track_timelines[filename] = timeline
            else:
                dashboard.status = '正在处理六路 SpeexDSP'
                channels = np.empty_like(microphones)
                for channel in range(MIC_COUNT):
                    channels[:, channel] = cancel_echo(microphones[:, channel], aligned)
                result, timeline = combine_echo_channels(channels, args, dashboard)
                save_wave(directory / 'aec.wav', result)
                tracks.append(('aec.wav', '回声消除后'))
                track_timelines['aec.wav'] = timeline
        if args.denoise and len(result) and not (args.aec and args.echo_backend == 'localvqe'):
            denoiser = Speex()
            try:
                save_wave(directory / 'denoised.wav', denoiser.process(result))
            finally:
                denoiser.close()
            tracks.append(('denoised.wav', '降噪后'))
            if 'aec.wav' in track_timelines:
                track_timelines['denoised.wav'] = track_timelines['aec.wav']
    finally:
        if dashboard.timeline:
            title = MODES[args.mode]
            if args.aec:
                title += f' · 扬声器 {args.speaker_volume}% · 参考延迟 {args.reference_delay_ms:g} ms'
            replay = dashboard.save(directory, tracks, title, track_timelines)
            print(f'同步回放 {replay}', flush=True)
    if interrupted:
        raise KeyboardInterrupt


def record_taps(args, angle):
    recorded = []
    count = RATE * 5 // BLOCK
    with open_device(args.serial, args.data_serial) as device:
        try:
            device.set_raw_audio(True)
            print(f'正在录制 {angle}°，现在敲三下。', flush=True)
            for block in blocks(device):
                recorded.append(block)
                if len(recorded) == count:
                    break
        finally:
            device.set_raw_audio(False)
    if len(recorded) != count:
        raise RuntimeError('原始音频提前结束。')
    return np.concatenate(recorded)


def calibrate(args):
    directory = Path(tempfile.mkdtemp(prefix='m260c-tap-', dir=args.output_dir))
    print(f'校准录音保存在 {directory}', flush=True)
    points = {}
    for angle in range(0, 360, 60):
        attempt = 0
        while angle not in points:
            wait_for_enter(f'将敲击位置移到顺时针 {angle}°')
            samples = record_taps(args, angle)
            attempt += 1
            save_wave(directory / f'angle-{angle:03d}-{attempt}.wav', samples)
            try:
                points[angle] = tap_peaks(samples)
            except ValueError as error:
                print(error, flush=True)
                continue
            print('        ch0    ch1    ch2    ch3    ch4    ch5')
            for index, peaks in enumerate(points[angle], 1):
                print(f'第 {index} 下' + ''.join(f'{peak:7.0f}' for peak in peaks))
    channels, reliable = channel_mapping(points)
    for angle, channel, confirmed in zip(points, channels, reliable):
        status = '峰值一致' if confirmed else '低置信度'
        print(f'{angle:3d}° → ch{channel}  {status}')
    if all(reliable):
        print('--channel-order ' + ','.join(map(str, channels)))


def channel_order(value):
    channels = tuple(int(index) for index in value.split(','))
    if len(channels) != MIC_COUNT or set(channels) != set(range(MIC_COUNT)):
        raise argparse.ArgumentTypeError('请输入通道 0–5 的排列。')
    return channels


def experiment_settings(base, settings):
    if not isinstance(settings, dict) or settings.get('mode') not in tuple(MODES):
        raise ValueError('请选择实验模式。')
    mode = settings['mode']
    args = argparse.Namespace(**vars(base), mode=mode, aec=None, angle=None)
    seconds = settings.get('seconds')
    if seconds is not None and (type(seconds) is not int or not 1 <= seconds <= 600):
        raise ValueError('时长须为 1–600 秒的整数，留空时采用默认时长。')
    args.seconds = seconds
    args.wake = settings.get('wake') is True and mode in ('localize', 'dynamic')
    args.denoise = settings.get('denoise') is True
    if mode in FIXED_BEAMS:
        angle = settings.get('angle')
        if type(angle) not in (int, float) or not 0 <= angle < 360:
            raise ValueError('固定角度范围为 [0, 360)。')
        args.angle = angle
    if mode == 'lcmv':
        null_angle = settings.get('nullAngle')
        if type(null_angle) not in (int, float) or not 0 <= null_angle < 360:
            raise ValueError('干扰角度范围为 [0, 360)。')
        if abs((null_angle - args.angle + 180) % 360 - 180) < 5:
            raise ValueError('目标与干扰角度至少相隔 5°。')
        args.null_angle = null_angle
    if mode in ('aec', 'dynamic-aec', 'parallel-aec', 'wake-replay', 'asr-replay'):
        args.echo_backend = settings.get('echoBackend', 'speex')
        if args.echo_backend not in ('speex', 'localvqe'):
            raise ValueError('请选择回声消除方案。')
        args.aec = True
        args.reference_delay_ms = 140 if mode in ('wake-replay', 'asr-replay') else settings.get('referenceDelayMs', 140)
        if type(args.reference_delay_ms) not in (int, float) or not 0 <= args.reference_delay_ms <= 2000:
            raise ValueError('AEC 参考延迟须在 0–2000 ms 范围内。')
        args.speaker_volume = settings.get('speakerVolume', 50)
        if type(args.speaker_volume) is not int or not 0 <= args.speaker_volume <= 100:
            raise ValueError('扬声器音量须为 0–100 的整数。')
        source = settings.get('source')
        if not isinstance(source, str) or '\x00' in source:
            raise ValueError('请输入有效的播放文件路径。')
        args.play = Path(source).expanduser()
        if not args.play.is_file():
            raise ValueError('找不到播放文件。请填写 Jetson 上的文件路径。')
    return args


def main():
    parser = argparse.ArgumentParser(description='启动 M260C 网页实验控制台。')
    parser.add_argument('--calibrate', action='store_true', help='在终端逐点敲击校准通道')
    parser.add_argument('--wake-model', type=Path, default=MODEL)
    parser.add_argument('--wake-words', type=Path, default=KEYWORD_PATH, help='Sherpa-ONNX 关键词词表')
    parser.add_argument('--wake-threshold', type=float, help="Sherpa-ONNX 触发阈值")
    parser.add_argument('--serial', help='CH9102 控制口')
    parser.add_argument('--data-serial', help='原始 PCM 串口')
    parser.add_argument('--zero-offset', type=float, default=0, help='ch0 的方位角')
    parser.add_argument('--counterclockwise', action='store_true', help='ch0 至 ch5 沿逆时针排列')
    parser.add_argument('--channel-order', type=channel_order, default='0,5,4,3,2,1')
    parser.add_argument('--output-dir', type=Path, default=Path(tempfile.gettempdir()), help='现有录音父目录')
    parser.add_argument('--asr-model', type=Path,
                        default=Path.home() / '.local/share/guidebot/deps/SenseVoiceSmall',
                        help='本地 SenseVoiceSmall 模型目录')
    parser.add_argument('--port', type=int, default=0, help='本机网页端口，0 为自动分配')
    parser.add_argument('--robot-interface', default='eth0')
    args = parser.parse_args()
    if args.wake_threshold is not None and not 0 < args.wake_threshold <= 1:
        parser.error('--wake-threshold 范围为 (0, 1]。')
    if not math.isfinite(args.zero_offset):
        parser.error('坐标偏移须为有限数值。')
    step = -60 if args.counterclockwise else 60
    microphones = [(channel, (args.zero_offset + index * step) % 360)
                   for index, channel in enumerate(args.channel_order)]
    try:
        if args.calibrate:
            calibrate(args)
            return 0
        with Dashboard(microphones, MODES, lambda settings: experiment_settings(args, settings),
                       port=args.port) as dashboard:
            while True:
                try:
                    experiment = dashboard.jobs.get(timeout=0.2)
                except Empty:
                    continue
                try:
                    status = run(experiment, dashboard)
                except (OSError, ValueError, RuntimeError, ImportError, wave.Error,
                        subprocess.CalledProcessError) as error:
                    dashboard.finish(f'实验失败 · {error}')
                else:
                    dashboard.finish(status or ('实验结束' if dashboard.replay else '实验已停止'))
    except KeyboardInterrupt:
        return 130
    except (OSError, EOFError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    raise SystemExit(main())

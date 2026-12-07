"""Six-channel XVF3800 experiments on Jetson."""

import argparse
from queue import Empty
from contextlib import ExitStack, contextmanager, redirect_stdout
import importlib.util
import io
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import wave

import numpy as np

from GuideBot.conversation.processing.localvqe import LocalVQEEcho
from m260c_adapter.array import CircularArray, RATE, pcm16
from m260c_adapter.asr_wake import ASRWakeDetector
from m260c_adapter.dashboard import Dashboard
from m260c_adapter.effects import Playback, decode_reference, parallel_processor
from m260c_adapter.mvdr import HOP, LATENCY, SuperdirectiveBeam


TOOLS = Path.home() / '.local/share/guidebot/xvf3800'
CAPTURE = 'hw:CARD=Array,DEV=0'
DEFAULT_PLAYBACK = Path(__file__).resolve().parents[3] / 'assets/audio/audio2.mp3'
BLOCK = 2080
FRAME_BYTES = 12
MODES = {
    'locate': '声源定位',
    'beam': '固定超指向波束',
    'dynamic': '动态超指向波束',
    'factory-aec': 'XVF3800 原厂 AEC · 机器人循环播放',
    'wake': '板载 ASR + LocalVQE · 小创热词重播',
}


def prepare_playback(source, directory):
    if not source.is_file():
        raise ValueError(f'找不到播放文件 {source}')
    try:
        _, samples = decode_reference(source, directory)
    except subprocess.CalledProcessError as error:
        raise ValueError(f'无法解码播放文件 {source}') from error
    return samples


def replay_tracks(output, factory_aec=False):
    tracks = []
    with wave.open(str(output / 'capture.wav'), 'rb') as source:
        samples = np.frombuffer(source.readframes(source.getnframes()), '<i2').reshape(-1, 6)
    labels = ('板载处理', '板载 ASR', '原始 Mic0', '原始 Mic1', '原始 Mic2', '原始 Mic3')
    if factory_aec:
        labels = (*labels[:5], 'XVF3800 板内远端参考')
    for index, label in enumerate(labels):
        name = f'channel-{index + 1}.wav'
        with wave.open(str(output / name), 'wb') as target:
            target.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
            target.writeframes(samples[:, index].tobytes())
        tracks.append((name, label))
    if (output / 'beam.wav').exists():
        tracks.insert(0, ('beam.wav', '超指向波束'))
    for name, label in (('aec-before.wav', 'LocalVQE 前（板载 ASR）'),
                        ('aec-after.wav', 'LocalVQE 后（热词输入）'),
                        ('aec-reference.wav', '机器人播放参考')):
        if (output / name).exists():
            tracks.append((name, label))
    return tracks


@contextmanager
def usb_control():
    sys.path.insert(0, str(TOOLS / 'pyusb/usr/lib/python3/dist-packages'))
    spec = importlib.util.spec_from_file_location('xvf_linux', TOOLS / 'xvf_linux.py')
    host = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(host)
    device = host.find()
    if device is None:
        raise RuntimeError('找不到 XVF3800 USB 控制接口。')
    try:
        yield device
    finally:
        device.close()


@contextmanager
def factory_reference_track():
    with usb_control() as device, redirect_stdout(io.StringIO()):
        previous = device.read('AUDIO_MGR_OP_CH6')
        try:
            device.write('AUDIO_MGR_OP_CH6', [4, 0])
            if tuple(device.read('AUDIO_MGR_OP_CH6')) != (4, 0):
                raise RuntimeError('XVF3800 板内参考路由设置失败。')
        except BaseException:
            device.write('AUDIO_MGR_OP_CH6', previous)
            raise
    try:
        yield
    finally:
        with usb_control() as device, redirect_stdout(io.StringIO()):
            device.write('AUDIO_MGR_OP_CH6', previous)


@contextmanager
def led_ring(args):
    with usb_control() as device:
        with redirect_stdout(io.StringIO()):
            previous = int(device.read('LED_EFFECT')[0])
            colors = device.read('LED_RING_COLOR')

        def write(name, values):
            with redirect_stdout(io.StringIO()):
                device.write(name, values)

        def show(angle):
            pixels = [0] * 12
            if angle is not None:
                index = round(args.led_zero + args.led_direction * angle / 30) % 12
                pixels[index] = 0x00C066
            write('LED_RING_COLOR', pixels)

        try:
            show(None)
            write('LED_EFFECT', [5])
            yield show
        finally:
            try:
                write('LED_RING_COLOR', colors)
            finally:
                write('LED_EFFECT', [previous])


@contextmanager
def process(command):
    with subprocess.Popen(command, stdout=subprocess.PIPE) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                child.terminate()


def run(args, dashboard=None):
    if not Path('/proc/asound/Array/stream0').exists():
        raise RuntimeError('Jetson 未识别到 XVF3800 USB 音频设备。')
    output = Path(tempfile.mkdtemp(prefix='xvf3800-', dir=args.output_dir))
    print(f'结果目录 {output}', flush=True)
    array = CircularArray(args.mic0_angle, clockwise=args.clockwise,
                          mic_count=4, radius=0.066 / math.sqrt(2), rms_floor=args.rms_floor)
    beam = SuperdirectiveBeam(array, args.angle) if args.mode in ('beam', 'dynamic') else None
    with ExitStack() as stack:
        detector = None
        if args.mode == 'wake':
            detector = ASRWakeDetector(args.asr_model)
            stack.callback(detector.close)
        playback_path = (args.playback or DEFAULT_PLAYBACK) if args.mode == 'factory-aec' else args.playback
        reference = prepare_playback(playback_path, output) if playback_path else None
        if dashboard is None:
            input('按 Enter 开始实验。')
        elif dashboard.stop.is_set():
            return
        else:
            dashboard.status = '正在采集'
        show = stack.enter_context(led_ring(args)) if args.mode in ('locate', 'dynamic') else None
        if args.mode == 'factory-aec':
            stack.enter_context(factory_reference_track())
        capture = stack.enter_context(process([
            'arecord', '-q', '-D', CAPTURE, '-t', 'raw', '-f', 'S16_LE',
            '-r', str(RATE), '-c', '6', '-d', str(args.seconds),
        ]))
        source = stack.enter_context(wave.open(str(output / 'capture.wav'), 'wb'))
        source.setparams((6, 2, RATE, 0, 'NONE', 'not compressed'))
        mono = None
        if beam is not None:
            mono = stack.enter_context(wave.open(str(output / 'beam.wav'), 'wb'))
            mono.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        playback = None
        if reference is not None:
            sink = None
            if args.mode == 'factory-aec':
                usb = subprocess.Popen([
                    'aplay', '-q', '-D', CAPTURE, '-t', 'raw', '-f', 'S16_LE',
                    '-r', str(RATE), '-c', '2', '--buffer-time=80000',
                ], stdin=subprocess.PIPE, bufsize=0)
                stack.enter_context(usb)

                def stop_usb():
                    if usb.poll() is None:
                        usb.terminate()

                stack.callback(stop_usb)

                def sink(chunk):
                    stereo = np.repeat(chunk, 2).tobytes()
                    sent = usb.stdin.write(stereo)
                    if sent != len(stereo):
                        raise OSError('XVF3800 USB 回声参考写入不完整。')

            playback = Playback(reference, args.robot_interface, args.speaker_volume,
                                loop=True, reference_sink=sink)

            def stop_playback():
                playback.stop.set()
                if playback.thread.ident is not None:
                    playback.thread.join()

            stack.callback(stop_playback)
        aec = None
        block_size = BLOCK
        if args.mode == 'wake':
            block_size = LocalVQEEcho.frame_samples
            aec = stack.enter_context(parallel_processor(1, threads=1, postprocess=False))
            aec_tracks = []
            for filename in ('aec-before.wav', 'aec-after.wav', 'aec-reference.wav'):
                track = stack.enter_context(wave.open(str(output / filename), 'wb'))
                track.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
                aec_tracks.append(track)
        capture_epoch = None
        was_paused = False
        log = stack.enter_context((output / 'events.tsv').open('w', encoding='utf-8'))
        print('seconds\tazimuth\thotword\tplayback', file=log)
        frames = 0
        angle = None
        shown = None
        beam_angle = args.angle
        skip = LATENCY
        written = 0
        last_direction = 0
        while dashboard is None or not dashboard.stop.is_set():
            data = capture.stdout.read(block_size * FRAME_BYTES)
            if not data:
                break
            source.writeframesraw(data)
            samples = np.frombuffer(data, '<i2').reshape(-1, 6)
            microphones = samples[:, 2:]
            if capture_epoch is None:
                capture_epoch = time.monotonic() - len(samples) / RATE
            offset = frames
            frames += len(samples)
            if show is not None:
                current = array.locate(microphones)
                if current is not None:
                    angle = current
                    last_direction = frames
                elif frames - last_direction >= RATE:
                    angle = None
                pixel = None if angle is None else round(args.led_zero + args.led_direction * angle / 30) % 12
                if pixel != shown:
                    show(angle)
                    shown = pixel
                if angle is not None:
                    print(f'{frames / RATE:.2f}s  {angle:.1f}°', flush=True)
                    if beam is not None and abs((angle - beam_angle + 180) % 360 - 180) >= 5:
                        beam.aim(array, angle)
                        beam_angle = angle
            if beam is not None:
                filtered = beam.process(microphones)
                discard = min(skip, len(filtered))
                skip -= discard
                filtered = filtered[discard:]
                mono.writeframesraw(pcm16(filtered * args.beam_gain).tobytes())
                written += len(filtered)
            if playback is not None and frames >= RATE // 2 and playback.thread.ident is None:
                playback.thread.start()
            paused = playback is not None and playback.paused.is_set()
            hit = False
            if aec is not None:
                near = samples[:, 1:2]
                aligned_reference = np.zeros(len(samples), dtype='<i2')
                started_at = playback.started_at if playback is not None and not paused else None
                if started_at is not None:
                    onset = round((started_at - capture_epoch) * RATE) + round(0.140 * RATE)
                    first = max(offset, onset)
                    last = min(frames, onset + len(reference))
                    if first < last:
                        aligned_reference[first - offset:last - offset] = reference[first - onset:last - onset]
                padding = block_size - len(near)
                filtered = aec(np.pad(near, ((0, padding), (0, 0))),
                               np.pad(aligned_reference, (0, padding)))[:len(near)]
                for track, pcm in zip(aec_tracks, (near, filtered, aligned_reference)):
                    track.writeframesraw(pcm.tobytes())
                hit = not paused and detector.detect(filtered)
            playback_event = ''
            if playback is not None:
                if playback.error is not None:
                    raise RuntimeError(f'机器人播放失败，{playback.error}')
                if hit and playback.volume:
                    playback.paused.set()
                    playback.restart.set()
                    detector.reset()
                    paused = True
                    playback_event = 'paused'
                elif was_paused and not paused:
                    playback_event = 'resumed'
                was_paused = paused
            if dashboard is not None:
                dashboard.update(frames / RATE, angle, beam_angle if beam is not None else None)
                if playback_event == 'paused':
                    dashboard.status = '检测到「小创」，播放暂停 3 秒'
                elif playback_event == 'resumed':
                    dashboard.status = '播放已恢复'
                elif hit and playback is None:
                    dashboard.status = '检测到热词「小创」'
            if hit:
                print(f'{frames / RATE:.2f}s  小创', flush=True)
            print(f'{frames / RATE:.3f}\t{angle if angle is not None else ""}\t{"小创" if hit else ""}\t{playback_event}', file=log)
        stopped = dashboard is not None and dashboard.stop.is_set()
        if not stopped and capture.wait():
            raise RuntimeError('六通道录音失败。')
        if playback is not None:
            stop_playback()
            if playback.error is not None:
                raise RuntimeError(f'机器人播放失败，{playback.error}')
        if detector is not None and detector.job is not None and detector.job.result():
            print('小创', flush=True)
            print(f'{frames / RATE:.3f}\t\t小创\t', file=log)
        if beam is not None:
            padding = LATENCY + (-frames % HOP)
            tail = beam.process(np.zeros((padding, 4)))
            mono.writeframesraw(pcm16(tail[skip:skip + frames - written] * args.beam_gain).tobytes())

    if dashboard is not None and frames:
        dashboard.save(output, replay_tracks(output, args.mode == 'factory-aec'), 'XVF3800 同步回放')


def serve(args):
    def validate(settings):
        if not isinstance(settings, dict):
            raise ValueError('实验设置无效。')
        mode = settings.get('mode')
        seconds = settings.get('seconds')
        angle = settings.get('angle')
        source = settings.get('source', '')
        if not isinstance(mode, str) or mode not in MODES or type(seconds) is not int or not 1 <= seconds <= 600:
            raise ValueError('请选择实验模式和 1–600 秒的录音时长。')
        if type(angle) not in (int, float) or not math.isfinite(angle):
            raise ValueError('固定角度须为有限数值。')
        if not isinstance(source, str):
            raise ValueError('播放文件路径无效。')
        playback = Path(source.strip()).expanduser() if mode in ('wake', 'factory-aec') and source.strip() else None
        return argparse.Namespace(**{**vars(args), 'mode': mode, 'seconds': seconds,
                                     'angle': angle, 'playback': playback})

    step = 90 if args.clockwise else -90
    microphones = [(index, (args.mic0_angle + index * step) % 360) for index in range(4)]
    with Dashboard(microphones, MODES, validate, port=args.port, xvf3800=True,
                   title='XVF3800 声学实验', seconds=args.seconds, angle=args.angle,
                   playback=str(args.playback or DEFAULT_PLAYBACK)) as dashboard:
        while True:
            try:
                job = dashboard.jobs.get(timeout=0.2)
            except Empty:
                continue
            try:
                run(job, dashboard)
            except (OSError, RuntimeError, ValueError, ImportError, wave.Error,
                    subprocess.CalledProcessError) as error:
                dashboard.finish(f'实验失败 · {error}')
            else:
                dashboard.finish('实验已停止' if dashboard.stop.is_set() else '实验结束')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=(*MODES, 'web'), nargs='?', default='web')
    parser.add_argument('--robot-interface', default='eth0')
    parser.add_argument('--speaker-volume', type=int, default=90, choices=range(101), metavar='0–100')
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--seconds', type=int, default=30)
    parser.add_argument('--angle', type=float, default=0)
    parser.add_argument('--mic0-angle', type=float, default=45)
    parser.add_argument('--clockwise', action='store_true')
    parser.add_argument('--led-zero', type=int, default=0)
    parser.add_argument('--led-direction', type=int, choices=(-1, 1), default=1)
    parser.add_argument('--rms-floor', type=float, default=3)
    parser.add_argument('--beam-gain', type=float, default=1)
    parser.add_argument('--output-dir', type=Path,
                        default=Path.home() / 'GuideBot-UniTree/recordings')
    parser.add_argument('--asr-model', type=Path,
                        default=TOOLS.parent / 'deps/SeACo')
    parser.add_argument('--playback', type=Path, help='经机器人扬声器播放的音频文件')
    args = parser.parse_args()
    if args.seconds <= 0 or not all(math.isfinite(value) for value in
                                    (args.angle, args.mic0_angle, args.rms_floor, args.beam_gain)):
        parser.error('时长须为正数，角度和增益须为有限数值。')
    if args.rms_floor <= 0 or args.beam_gain <= 0:
        parser.error('定位门限和波束增益须为正数。')
    try:
        if args.playback is not None and args.mode not in ('wake', 'factory-aec', 'web'):
            parser.error('--playback 用于热词或原厂 AEC 实验。')
        args.output_dir.mkdir(parents=True, exist_ok=True)
        if args.mode == 'web':
            serve(args)
        else:
            run(args)
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, ValueError, ImportError, wave.Error) as error:
        parser.exit(1, f'{error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

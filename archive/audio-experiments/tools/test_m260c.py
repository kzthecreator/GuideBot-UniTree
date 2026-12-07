"""Test M260C USB audio independently of GuideBot."""

import argparse
import json
import math
import os
from pathlib import Path
import select
import shutil
import struct
import subprocess
import tempfile
import time
import wave


def duration_seconds(value):
    seconds = int(value)
    if not 1 <= seconds <= 999:
        raise argparse.ArgumentTypeError("录音秒数须为 1–999 的整数。")
    return seconds


def volume_percent(value):
    percent = int(value[:-1] if value.endswith("%") else value)
    if not 0 <= percent <= 100:
        raise argparse.ArgumentTypeError("播放音量须为 0–100%。")
    return percent


def recording_levels(recording):
    with wave.open(str(recording), "rb") as original:
        params = original.getparams()
        samples = [sample for (sample,) in struct.iter_unpack("<h", original.readframes(params.nframes))]
    peak = max(map(abs, samples), default=0)
    rms = math.sqrt(sum(sample * sample for sample in samples) / len(samples)) if samples else 0
    print(f"录音电平  峰值 {peak / 32768:.1%}  RMS {rms / 32768:.1%}", flush=True)
    if not peak:
        print("录音没有检测到信号。", flush=True)


def wait_for_enter(label):
    with open("/dev/tty", encoding="utf-8") as terminal:
        print(f"{label}，按 Enter 开始（Ctrl+C 退出）。", flush=True)
        for line in terminal:
            if line == "\n":
                break
        else:
            raise EOFError("未收到 Enter。")


def run_audio(label, command, mixer_command=None):
    wait_for_enter(label)
    if mixer_command:
        subprocess.run(mixer_command, check=True)
    subprocess.run(command, check=True)


def capture_command(device, duration, recording):
    return ["arecord", "-D", device, "-t", "wav", "-f", "S16_LE", "-r", "16000",
            "-c", "1", "-d", str(duration), "-V", "mono", "--", recording]


def send_frame(port, kind, message_id, payload):
    frame = struct.pack("<BBBHH", 0xA5, 1, kind, len(payload), message_id) + payload
    port.write(frame + bytes((-sum(frame) & 0xFF,)))
    port.flush()


def serial_frames(port, buffer, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        while len(buffer) >= 8:
            if buffer[:2] != b"\xa5\x01":
                del buffer[0]
                continue
            kind, size, message_id = struct.unpack_from("<BHH", buffer, 2)
            frame_size = size + 8
            if len(buffer) < frame_size:
                break
            frame = bytes(buffer[:frame_size])
            del buffer[:frame_size]
            if sum(frame) & 0xFF:
                continue
            yield kind, message_id, frame[7:-1]
        if not select.select([port], [], [], max(0, deadline - time.monotonic()))[0]:
            return
        chunk = os.read(port.fileno(), 4096)
        if not chunk:
            return
        buffer.extend(chunk)


def beam_responses(port, buffer, pending, timeout, listen_for_handshake=False, label=None):
    for kind, message_id, payload in serial_frames(port, buffer, timeout):
        if kind == 1:
            send_frame(port, 0xFF, message_id, payload)
            listen_for_handshake = False
        elif kind == 5 and message_id in pending:
            action = label or f"beam {message_id - 1}"
            response = json.loads(payload)
            if response.get("code") != 0:
                raise ValueError(f"{action} 被固件拒绝：{response}")
            print(f"{action} 已确认", flush=True)
            pending.remove(message_id)
        if not pending and not listen_for_handshake:
            return
    if pending:
        if label:
            raise ValueError(f"未收到{label}的固件回执。")
        missing = ", ".join(str(message_id - 1) for message_id in sorted(pending))
        raise ValueError(f"未收到这些波束的固件回执：{missing}")


def serial_device(serial_path, pattern, description):
    if serial_path is None:
        candidates = sorted(Path("/dev/serial/by-id").glob(pattern))
        if len(candidates) != 1:
            raise ValueError(f"无法唯一识别{description}，请指定设备路径。")
        serial_path = str(candidates[0].resolve())
    if not os.access(serial_path, os.R_OK | os.W_OK):
        raise PermissionError(f"无法读写串口 {serial_path}，请检查设备权限。")
    subprocess.run(["stty", "-F", serial_path, "115200", "raw", "-echo", "cs8",
                    "-parenb", "-cstopb", "-crtscts", "clocal"], check=True)
    return serial_path


def control_device(serial_path):
    return serial_device(serial_path, "usb-WCH.CN_USB_Single_Serial_*-if00", "CH9102 控制串口")


def collect_raw_pcm(data, target, timeout):
    pcm = bytearray()
    previous_id = None
    discontinuities = 0
    for kind, message_id, payload in serial_frames(data, bytearray(), timeout):
        if kind != 6:
            continue
        if previous_id is not None and message_id != (previous_id + 1) % 65536:
            discontinuities += 1
        previous_id = message_id
        pcm.extend(payload)
        if len(pcm) >= target:
            break
    return pcm[:min(target, len(pcm) // 16 * 16)], discontinuities


def raw_test(args, playback, mixer_command):
    control_path = control_device(args.serial)
    data_path = serial_device(args.data_serial, "usb-EII_ListenGo_Circular_6-Microphone_*-if03", "原始音频串口")
    with open(control_path, "r+b", buffering=0) as control, open(data_path, "rb", buffering=0) as data:
        control_buffer = bytearray()
        beam_responses(control, control_buffer, set(), 0.75, listen_for_handshake=True)
        wait_for_enter(f"录制 {args.seconds} 秒原始音频")
        target = args.seconds * 16000 * 8 * 2
        try:
            send_frame(control, 5, 101, b'{"type":"get_original_audio","content":{"audio":1}}')
            beam_responses(control, control_buffer, {101}, 2, label="启动原始音频")
            pcm, discontinuities = collect_raw_pcm(data, target, args.seconds + 3)
        finally:
            send_frame(control, 5, 102, b'{"type":"get_original_audio","content":{"audio":0}}')
            try:
                beam_responses(control, control_buffer, {102}, 2, label="停止原始音频")
            except ValueError as error:
                print(error, flush=True)
    if not pcm:
        raise ValueError("未收到完整的原始 PCM 采样帧。")
    if discontinuities:
        print(f"音频包 ID 有 {discontinuities} 次不连续，已保留收到的音频。", flush=True)
    if len(pcm) < target:
        print(f"收到 {len(pcm) / 256000:.2f} 秒原始音频，将保存并试听这段音频。", flush=True)

    directory = Path(tempfile.mkdtemp(prefix="m260c-raw-", dir="/tmp"))
    channels = save_raw_channels(pcm, directory)
    print(f"原始录音已保存至 {directory}", flush=True)
    for index, recording in enumerate(channels, 1):
        run_audio(f"试听 CH{index:02d}", ["aplay", "-D", playback, "--", recording],
                  mixer_command if index == 1 else None)


def save_raw_channels(pcm, directory):
    channels = [bytearray() for channel in range(8)]
    for frame in struct.iter_unpack("<8h", pcm):
        for channel, sample in zip(channels, frame):
            channel.extend(struct.pack("<h", sample))
    recordings = []
    for index, channel in enumerate(channels, 1):
        recording = directory / f"ch{index:02d}.wav"
        with wave.open(str(recording), "wb") as output:
            output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            output.writeframes(channel)
        recordings.append(recording)
    return recordings


def beam_test(serial_path, capture, recording):
    serial_path = control_device(serial_path)
    with open(serial_path, "r+b", buffering=0) as port:
        serial_buffer = bytearray()

        def select_beam(beam):
            payload = json.dumps({"type": "manual_wakeup", "content": {"beam": beam}}).encode()
            send_frame(port, 5, beam + 1, payload)
            print(f"{beam}–{beam + 1} 秒：beam {beam}", flush=True)

        print(f"使用控制串口 {serial_path}", flush=True)
        beam_responses(port, serial_buffer, set(), 0.75, listen_for_handshake=True)
        wait_for_enter("保持同一方向连续发声 6 秒，避免说出唤醒词")
        select_beam(0)
        beam_responses(port, serial_buffer, {1}, 2)
        command = capture_command(capture, 6, "-")
        command[command.index("wav")] = "raw"
        with subprocess.Popen(command, stdout=subprocess.PIPE) as recorder:
            try:
                with wave.open(str(recording), "wb") as audio:
                    audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                    for beam in range(6):
                        if beam:
                            select_beam(beam)
                        samples = recorder.stdout.read(32000)
                        audio.writeframesraw(samples)
                        if len(samples) != 32000:
                            raise ValueError(f"录音在 beam {beam} 提前结束。文件：{recording}")
                if recorder.wait():
                    raise subprocess.CalledProcessError(recorder.returncode, command)
            finally:
                if recorder.poll() is None:
                    recorder.terminate()
        try:
            beam_responses(port, serial_buffer, set(range(2, 7)), 2)
        except ValueError as error:
            print(f"{error}。请按回执判断测试是否有效。", flush=True)


def duplex_test(source, capture, playback, recording, mixer_command):
    with tempfile.TemporaryDirectory(prefix="m260c-play-") as directory:
        decoded = Path(directory) / "playback.wav"
        subprocess.run([
            "gst-launch-1.0", "-q", "filesrc", f"location={source}", "!", "decodebin",
            "!", "audioconvert", "!", "audioresample", "!",
            "audio/x-raw,format=S16LE,rate=48000,channels=2", "!", "wavenc",
            "!", "filesink", f"location={decoded}",
        ], check=True)
        with wave.open(str(decoded), "rb") as audio:
            duration = math.ceil(audio.getnframes() / audio.getframerate()) + 2

        wait_for_enter(f"播放 {source.name} 并录音 {duration} 秒")
        if mixer_command:
            subprocess.run(mixer_command, check=True)
        command = capture_command(capture, duration, recording)
        with subprocess.Popen(command) as recorder:
            try:
                time.sleep(0.3)
                if recorder.poll() is not None:
                    raise subprocess.CalledProcessError(recorder.returncode, command)
                subprocess.run(["aplay", "-D", playback, "--", decoded], check=True)
                if recorder.wait():
                    raise subprocess.CalledProcessError(recorder.returncode, command)
            finally:
                if recorder.poll() is None:
                    recorder.terminate()


def main():
    parser = argparse.ArgumentParser(description="独立测试 M260C USB 播放和录音。")
    modes = parser.add_subparsers(dest="mode", required=True)
    play = modes.add_parser("play", help="播放提示音或指定 WAV")
    play.add_argument("wav", nargs="?", type=Path)
    for mode, help_text in (("record", "录音"), ("both", "播放提示音、录音、回放录音")):
        command = modes.add_parser(mode, help=help_text)
        command.add_argument("seconds", nargs="?", type=duration_seconds, default=5)
    duplex = modes.add_parser("duplex", help="同时播放音频并录音，然后回放录音")
    default_source = Path(__file__).resolve().parents[3] / "assets/audio/audio2.mp3"
    duplex.add_argument("source", nargs="?", type=Path, default=default_source)
    beam = modes.add_parser("beam", help="录音六秒，每秒切换一个波束")
    beam.add_argument("--serial", help="CH9102 控制串口路径，默认自动识别")
    raw = modes.add_parser("raw", help="录制原始串口 PCM，拆分并逐通道试听")
    raw.add_argument("seconds", nargs="?", type=duration_seconds, default=5)
    raw.add_argument("--serial", help="CH9102 控制串口路径")
    raw.add_argument("--data-serial", help="原始音频串口路径")
    for command in (play, modes.choices["both"], duplex, raw):
        command.add_argument("--volume", type=volume_percent, help="设置声卡 PCM 音量（0–100%%）")
    args = parser.parse_args()

    capture = os.environ.get("M260C_CAPTURE_DEVICE", "hw:CARD=L6Microphone,DEV=0")
    playback = os.environ.get("M260C_PLAYBACK_DEVICE", "plughw:CARD=Device,DEV=0")
    sample = getattr(args, "wav", None) or Path("/usr/share/sounds/alsa/Front_Center.wav")
    if args.mode == "duplex":
        sample = args.source
        if not shutil.which("gst-launch-1.0"):
            parser.error("找不到 gst-launch-1.0。")
    mixer_command = None
    volume = getattr(args, "volume", None)
    if volume is not None:
        if not shutil.which("amixer"):
            parser.error("找不到 amixer。")
        mixer_card = os.environ.get("M260C_MIXER_CARD", "Device")
        mixer_command = ["amixer", "-c", mixer_card, "sset", "PCM", f"{volume}%"]

    if args.mode != "record":
        if not shutil.which("aplay"):
            parser.error("找不到 aplay。")
        if args.mode in ("play", "both", "duplex") and (not sample.is_file() or not os.access(sample, os.R_OK)):
            parser.error(f"无法读取播放文件 {sample}")
    if args.mode not in ("play", "raw") and not shutil.which("arecord"):
        parser.error("找不到 arecord。")

    if args.mode in ("play", "both"):
        run_audio(f"在 {playback} 播放测试音", ["aplay", "-D", playback, "--", sample], mixer_command)
    if args.mode == "play":
        return
    if args.mode == "raw":
        raw_test(args, playback, mixer_command)
        return

    recording = Path(tempfile.mkdtemp(prefix="m260c-test-", dir="/tmp")) / "microphone.wav"
    if args.mode == "beam":
        beam_test(args.serial, capture, recording)
    elif args.mode == "duplex":
        duplex_test(sample, capture, playback, recording, mixer_command)
    else:
        run_audio(f"从 {capture} 录音 {args.seconds} 秒",
                  capture_command(capture, args.seconds, recording))
    print(f"录音已保存至 {recording}", flush=True)
    recording_levels(recording)
    if args.mode in ("both", "duplex", "beam"):
        run_audio(f"在 {playback} 回放录音", ["aplay", "-D", playback, "--", recording])


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"{error.cmd[0]} 执行失败，退出码 {error.returncode}。") from None
    except (EOFError, OSError, ValueError, wave.Error) as error:
        raise SystemExit(str(error)) from None

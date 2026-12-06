import os
from pathlib import Path
import select
import struct
import subprocess
import time


def send_frame(port, kind, message_id, payload):
    frame = struct.pack("<BBBHH", 0xA5, 1, kind, len(payload), message_id) + payload
    port.write(frame + bytes((-sum(frame) & 0xFF,)))
    port.flush()


def serial_frames(port, buffer, timeout, trace=None):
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
                if trace is not None:
                    trace('serial.checksum_error', message_id=message_id, bytes=frame_size)
                continue
            if trace is not None:
                trace('serial.frame', message_id=message_id, frame_kind=kind, bytes=size)
            yield kind, message_id, frame[7:-1]
        started = time.monotonic() if trace is not None else None
        if not select.select([port], [], [], max(0, deadline - time.monotonic()))[0]:
            if trace is not None:
                trace('serial.timeout', started, buffered_bytes=len(buffer))
            return
        ready = time.monotonic() if trace is not None else None
        chunk = os.read(port.fileno(), 4096)
        if trace is not None:
            trace('serial.read', ready, wait_ms=(ready-started)*1000,
                  read_ms=(time.monotonic()-ready)*1000, bytes=len(chunk))
        if not chunk:
            return
        buffer.extend(chunk)


def serial_device(serial_path, pattern, description):
    if serial_path is None:
        candidates = sorted(Path("/dev/serial/by-id").glob(pattern))
        if not candidates:
            raise ValueError(f"未检测到{description}；请检查M260C的USB数据连接和供电。")
        if len(candidates) > 1:
            choices = ', '.join(str(path) for path in candidates)
            raise ValueError(f"检测到多个{description}：{choices}；请指定设备路径。")
        serial_path = str(candidates[0].resolve())
    if not os.access(serial_path, os.R_OK | os.W_OK):
        raise PermissionError(f"无法读写串口 {serial_path}，请检查设备权限。")
    subprocess.run(["stty", "-F", serial_path, "115200", "raw", "-echo", "cs8",
                    "-parenb", "-cstopb", "-crtscts", "clocal"], check=True)
    return serial_path


def control_device(serial_path):
    return serial_device(serial_path, "usb-WCH.CN_USB_Single_Serial_*-if00", "CH9102 控制串口")

import json
import os
import termios
from contextlib import contextmanager

import numpy as np

from .array import PCM_CHANNELS
from .serial import control_device, send_frame, serial_device, serial_frames


class Device:
    def __init__(self, control, data):
        self.control = control
        self.data = data
        self.control_buffer = bytearray()
        self.data_buffer = bytearray()
        self.message_id = 100
        self.trace = None

    def control_frames(self, timeout):
        for kind, message_id, payload in serial_frames(self.control, self.control_buffer, timeout):
            if kind == 1:
                send_frame(self.control, 255, message_id, payload)
            elif kind == 5:
                yield message_id, json.loads(payload)

    def set_raw_audio(self, enabled):
        payload = json.dumps({'type': 'get_original_audio', 'content': {'audio': int(enabled)}}).encode()
        for _ in range(2):
            self.message_id += 1
            send_frame(self.control, 5, self.message_id, payload)
            for message_id, response in self.control_frames(3):
                if message_id != self.message_id:
                    continue
                if response.get('code') != 0:
                    raise ValueError(f'原始音频控制被固件拒绝：{response}')
                return
        action = '开启' if enabled else '关闭'
        raise ValueError(f'M260C {action}原始音频失败，控制串口重试后仍未收到固件回执。')

    def audio(self):
        while True:
            received = False
            for kind, _, payload in serial_frames(self.data, self.data_buffer, 2, self.trace):
                if kind == 6:
                    received = True
                    yield payload
            if not received:
                raise ValueError('两秒内未收到原始音频。')


@contextmanager
def open_device(control_path, data_path):
    control_path = control_device(control_path)
    data_path = serial_device(data_path, 'usb-EII_ListenGo_Circular_6-Microphone_*-if03', '原始音频串口')
    if os.path.samefile(control_path, data_path):
        raise ValueError('控制口和原始音频口需要使用两个设备。')
    with open(control_path, 'r+b', buffering=0) as control, open(data_path, 'rb', buffering=0) as data:
        termios.tcflush(data, termios.TCIFLUSH)
        device = Device(control, data)
        for _ in device.control_frames(0.75):
            pass
        yield device


def blocks(device, frames):
    pending = bytearray()
    size = frames * PCM_CHANNELS * 2
    for payload in device.audio():
        pending.extend(payload)
        while len(pending) >= size:
            block = bytes(pending[:size])
            del pending[:size]
            yield np.frombuffer(block, dtype='<i2').reshape(frames, PCM_CHANNELS)


@contextmanager
def raw_audio(control_path, data_path):
    with open_device(control_path, data_path) as device:
        try:
            device.set_raw_audio(True)
            yield device
        finally:
            device.set_raw_audio(False)

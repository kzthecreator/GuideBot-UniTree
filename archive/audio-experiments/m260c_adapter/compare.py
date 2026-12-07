"""Record the G1 multicast microphone alongside the M260C raw stream."""

import re
import wave
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event

import numpy as np

from GuideBot.robot.audio.runtime import microphone_packets

from .array import PCM_CHANNELS, RATE
from .device import open_device
from .effects import save_wave


def record_comparison(args, dashboard, directory, blocks):
    from funasr import AutoModel
    import torch

    if not (args.asr_model / 'model.pt').is_file():
        raise ValueError('找不到 SenseVoiceSmall 模型，请检查 --asr-model。')
    dashboard.status = '正在加载本地转写模型，请稍候'
    model = AutoModel(model=str(args.asr_model), disable_update=True,
                      device='cuda:0' if torch.cuda.is_available() else 'cpu')
    if dashboard.stop.is_set():
        return

    stop_robot = Event()
    robot_ready = Event()
    start = Event()
    limit = (args.seconds or 10) * RATE

    def capture_robot():
        stats = {'microphone_packets': 0, 'nonzero_packets': 0}
        pcm = bytearray()
        with closing(microphone_packets(stop_robot, stats)) as packets:
            next(packets)
            robot_ready.set()
            for packet in packets:
                if dashboard.stop.is_set():
                    break
                if start.is_set():
                    pcm.extend(packet[:limit * 2 - len(pcm)])
                    if len(pcm) >= limit * 2:
                        break
        return np.frombuffer(pcm, dtype='<i2')

    dashboard.status = '正在等待两路麦克风，请在显示开始录音后说话'
    raw_path = directory / 'raw-8ch.wav'
    with open_device(args.serial, args.data_serial) as device, ThreadPoolExecutor(1) as pool:
        robot = pool.submit(capture_robot)
        try:
            while not robot_ready.wait(0.1):
                if robot.done():
                    robot.result()
                if dashboard.stop.is_set():
                    return
            device.set_raw_audio(True)
            try:
                with wave.open(str(raw_path), 'wb') as raw:
                    raw.setparams((PCM_CHANNELS, 2, RATE, 0, 'NONE', 'not compressed'))
                    frames = 0
                    for block in blocks(device):
                        if dashboard.stop.is_set():
                            break
                        if robot.done():
                            robot.result()
                        if not start.is_set():
                            start.set()
                            dashboard.status = '正在录音，请说一句话'
                            continue
                        block = block[:limit - frames]
                        raw.writeframesraw(block.tobytes())
                        frames += len(block)
                        dashboard.update(frames / RATE, None, None)
                        if frames >= limit:
                            break
            finally:
                device.set_raw_audio(False)
            if dashboard.stop.is_set():
                stop_robot.set()
            robot_audio = robot.result()
        finally:
            stop_robot.set()

    with wave.open(str(raw_path), 'rb') as raw:
        module_audio = np.frombuffer(raw.readframes(raw.getnframes()), dtype='<i2')
    module_audio = module_audio.reshape(-1, PCM_CHANNELS)[:, args.channel_order[0]]
    if not len(module_audio) or not len(robot_audio):
        raise ValueError('至少一路麦克风没有录到音频。')

    tracks = [('g1-mic.wav', 'G1 原装麦克风'), ('m260c-mic.wav', 'M260C 单麦（ch0）')]
    transcripts = {}
    dashboard.status = '正在本地转写'
    for (name, _), samples in zip(tracks, (robot_audio, module_audio)):
        save_wave(directory / name, samples)
    for (name, _), samples in zip(tracks, (robot_audio, module_audio)):
        try:
            result = model.generate(input=samples.astype(np.float32) / 32768,
                                    language='zh', use_itn=True, disable_pbar=True)
            message = re.sub(r'<\|.*?\|>', '', result[0]['text']).strip() if result else ''
            transcripts[name] = message or '未识别到语音'
        except Exception as error:
            transcripts[name] = f'转写失败 · {error}'
    replay = dashboard.save(directory, tracks, '双麦录音与转写对比', transcripts=transcripts)
    print(f'同步回放 {replay}', flush=True)

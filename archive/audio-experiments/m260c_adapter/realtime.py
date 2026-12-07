"""Live six-microphone AEC experiment and 16 ms timing report."""

import errno
import json
import time
import wave
from contextlib import ExitStack

import numpy as np

from GuideBot.conversation.processing.localvqe import LocalVQEEcho

from .array import MIC_COUNT, PCM_CHANNELS, RATE, pcm16
from .device import open_device
from .effects import parallel_processor


TRACKS = [
    ('raw-mix.wav', '原始六路平均'),
    ('localvqe-v1.4.wav', '六路 AEC 后'),
    ('localvqe-v1.4-denoised.wav', 'SpeexDSP 降噪后'),
    ('localvqe-v1.4-agc.wav', '完整链路（含 AGC2）'),
]


def capture_parallel(args, dashboard, directory, player, blocks, wake_detector=None):
    hop = LocalVQEEcho.frame_samples
    period = hop / RATE
    delay_samples = round(args.reference_delay_ms * RATE / 1000)
    times, delays = [], []
    late = 0
    serial_error = None
    epoch = None
    reference_start = None
    previous_start = None
    wake_events = []
    wake_replay = wake_detector is not None
    keyword = '小创' if args.mode == 'asr-replay' else '小创小创'
    tracks = TRACKS
    if wake_replay:
        tracks = [('ch0.wav', '原始 ch0'), (TRACKS[1][0], 'ch0 AEC 后')]

    with ExitStack() as stack:
        process = stack.enter_context(parallel_processor(1, threads=1, postprocess=False) if wake_replay else parallel_processor(MIC_COUNT))
        device = stack.enter_context(open_device(args.serial, args.data_serial))
        files = []
        for name, channels in [('raw-8ch.wav', PCM_CHANNELS), ('aec-reference.wav', 1),
                               *((name, 1) for name, _ in tracks)]:
            audio = stack.enter_context(wave.open(str(directory / name), 'wb'))
            audio.setparams((channels, 2, RATE, 0, 'NONE', 'not compressed'))
            files.append(audio)

        device.set_raw_audio(True)
        try:
            for index, block in enumerate(blocks(device, hop)):
                if dashboard.stop.is_set():
                    break
                if player.error is not None:
                    raise RuntimeError(f'播放失败，{player.error}')
                begin = time.monotonic()
                if epoch is None:
                    epoch = begin
                offset = index * hop
                if offset >= RATE // 2 and player.thread.ident is None:
                    player.thread.start()

                if wake_replay and player.paused.is_set():
                    silence = bytes(hop * 2)
                    files[0].writeframesraw(block.tobytes())
                    files[1].writeframesraw(silence)
                    files[2].writeframesraw(block[:, 0].tobytes())
                    files[3].writeframesraw(silence)
                    dashboard.update((offset + hop) / RATE, None, None)
                    dashboard.status = '唤醒成功 · 停播 3 秒后重播'
                    if offset + hop >= args.seconds * RATE:
                        break
                    continue

                reference = np.zeros(hop, dtype='<i2')
                started_at = player.started_at
                if started_at is not None:
                    if started_at != previous_start:
                        previous_start = started_at
                        reference_start = round((started_at - epoch) * RATE) + hop + delay_samples
                    first = max(offset, reference_start)
                    last = min(offset + hop, reference_start + len(player.samples))
                    if first < last:
                        reference[first-offset:last-offset] = (
                            player.samples[first-reference_start:last-reference_start])

                if wake_replay:
                    raw_input = block[:, 0]
                    aec_output = process(raw_input[:, None], reference)
                    outputs = (aec_output,)
                else:
                    microphones = block[:, args.channel_order]
                    raw_input = pcm16(microphones.mean(axis=1))
                    outputs = process(microphones, reference)
                if wake_replay and wake_detector.detect(aec_output):
                    if player.volume:
                        player.paused.set()
                        player.restart.set()
                    wake_detector.reset()
                    wake_events.append(round((offset + hop) / RATE, 3))
                    print(f'{keyword} · 请求停播 3 秒后重播 · {wake_events[-1]} s', flush=True)
                for audio, samples in zip(files, (block, reference, raw_input, *outputs)):
                    audio.writeframesraw(samples.tobytes())
                finish = time.monotonic()
                scheduled = epoch + index * period
                times.append(finish - begin)
                delays.append(max(0, begin - scheduled))
                late += finish - scheduled > period
                dashboard.update((offset + hop) / RATE, None, None)
                dashboard.status = f'实时处理 · {len(times)} 包 · 迟到 {late} 包'
                if wake_replay:
                    dashboard.status += f' · {keyword}触发 {len(wake_events)} 次'
                if offset + hop >= args.seconds * RATE:
                    break

        except OSError as error:
            if error.errno not in (errno.EIO, errno.ENODEV):
                raise
            serial_error = error
        finally:
            player.stop.set()
            try:
                device.set_raw_audio(False)
            except OSError as error:
                if error.errno not in (errno.EIO, errno.ENODEV):
                    raise
                if serial_error is None:
                    serial_error = error
            finally:
                if player.thread.ident is not None:
                    player.thread.join()

        if not wake_replay:
            _, filtered, adjusted = process(None, None)
            files[-2].writeframesraw(filtered.tobytes())
            files[-1].writeframesraw(adjusted.tobytes())
        if player.error is not None:
            raise RuntimeError(f'播放失败，{player.error}')

    if not times:
        if serial_error is not None:
            raise serial_error
        return
    costs = np.asarray(times) * 1000
    report = {
        'reference_delay_ms': args.reference_delay_ms,
        'packets': len(times),
        'over_budget': sum(t > period for t in times),
        'late': late,
        'mean_ms': round(float(costs.mean()), 2),
        'p99_ms': round(float(np.percentile(costs, 99)), 2),
        'max_ms': round(float(costs.max()), 2),
        'max_start_lag_ms': round(max(delays) * 1000, 2),
        'p99_headroom_ms': round(period * 1000 - float(np.percentile(costs, 99)), 2),
    }
    if wake_replay:
        report['wake_events'] = wake_events
    (directory / 'timing.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    title = f'六路实时 AEC ＋降噪＋AGC · 扬声器 {args.speaker_volume}%'
    print(f'实时处理统计 {report}', flush=True)
    if wake_replay:
        title = f'{keyword} · ch0 唤醒重播 · 扬声器 {args.speaker_volume}%'
    if serial_error is not None:
        title += ' · 串口中断，已保存录音'
    title += f' · 参考延迟 {args.reference_delay_ms:g} ms'
    dashboard.save(directory, tracks, title, timing=report)
    if serial_error is not None:
        raise RuntimeError(f'M260C 串口通信中断（{serial_error}），已保存可回放的录音。') from serial_error

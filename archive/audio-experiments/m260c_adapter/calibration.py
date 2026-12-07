import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.signal import find_peaks

from .array import MIC_COUNT, RATE


def tap_peaks(samples):
    step = RATE // 100
    microphones = samples[:, :MIC_COUNT].astype(float)
    microphones -= np.median(microphones, axis=0)
    bins = np.max(np.abs(microphones.reshape(-1, step, MIC_COUNT)), axis=1)
    envelope = bins.max(axis=1)
    floor = np.median(envelope)
    taps, _ = find_peaks(envelope, distance=24, height=max(80, floor * 4), prominence=max(60, floor * 3))
    if len(taps) != 3:
        raise ValueError(f'检测到 {len(taps)} 次敲击，请在同一位置重录三下。')
    return np.stack([bins[max(0, tap - 1):tap + 3].max(axis=0) for tap in taps])


def channel_mapping(points):
    peaks = np.stack([points[angle] for angle in range(0, 360, 60)])
    ratios = peaks / peaks.max(axis=2, keepdims=True)
    scores = np.median(20 * np.log10(np.maximum(ratios, 1e-6)), axis=1)
    rows, channels = linear_sum_assignment(-scores)
    reliable = []
    for row, channel in zip(rows, channels):
        runner_up = np.max(np.delete(scores[row], channel))
        agreement = np.count_nonzero(peaks[row].argmax(axis=1) == channel)
        reliable.append(bool(agreement >= 2 and scores[row, channel] - runner_up >= 2))
    return channels.tolist(), reliable

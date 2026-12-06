import numpy as np


RATE = 16000
MIC_COUNT = 6
PCM_CHANNELS = 8
SRP_FRAME = 512
SRP_HOP = SRP_FRAME // 2
VOTE_KERNEL = np.exp(-0.5 * (np.arange(-24, 25) / 8) ** 2)


def pcm16(samples):
    return np.clip(np.rint(samples), -32768, 32767).astype('<i2')


def mix_microphones(block):
    return pcm16(block[:, :MIC_COUNT].mean(axis=1))

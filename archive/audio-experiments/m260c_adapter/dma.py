import numpy as np
from scipy.signal import lfilter

from .array import MIC_COUNT


DESIGN_SIZE = 1024
FILTER_DELAY = 128


class DifferentialBeam:
    def __init__(self, array, angle):
        angular_frequency = 2 * np.pi * np.fft.rfftfreq(DESIGN_SIZE)[:, None]
        front, rear = (np.exp(-1j * angular_frequency * delay)
                       for delay in array.delays([angle, angle + 180]))
        weights = front.conj() / MIC_COUNT
        rear_gain = np.sum(weights * rear, axis=1, keepdims=True)
        difference = rear.conj() - front.conj() * rear_gain.conj()
        difference_energy = np.sum(abs(difference) ** 2, axis=1, keepdims=True)
        safe_energy = np.maximum(difference_energy, 1e-12)
        correction = -rear_gain * difference / safe_energy
        correction_size = np.linalg.norm(correction, axis=1, keepdims=True)
        budget = np.sqrt(1 - 1 / MIC_COUNT)
        weights += correction * np.minimum(1, budget / np.maximum(correction_size, 1e-12))
        impulse = np.fft.fftshift(np.fft.irfft(weights, n=DESIGN_SIZE, axis=0), axes=0)
        center = DESIGN_SIZE // 2
        taps = impulse[center - FILTER_DELAY:center + FILTER_DELAY + 1]
        self.taps = taps * np.hanning(len(taps))[:, None]
        self.state = np.zeros((len(taps) - 1, MIC_COUNT))

    def process(self, microphones):
        output = np.zeros(len(microphones))
        for channel in range(MIC_COUNT):
            filtered, self.state[:, channel] = lfilter(
                self.taps[:, channel], [1], microphones[:, channel], zi=self.state[:, channel],
            )
            output += filtered
        return output

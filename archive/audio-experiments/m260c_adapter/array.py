import numpy as np


RATE = 16000
MIC_COUNT = 6
PCM_CHANNELS = 8
SRP_FRAME = 512
SRP_HOP = SRP_FRAME // 2
VOTE_KERNEL = np.exp(-0.5 * (np.arange(-24, 25) / 8) ** 2)


def pcm16(samples):
    return np.clip(np.rint(samples), -32768, 32767).astype('<i2')


class CircularArray:
    def __init__(self, offset=0, clockwise=True, mic_count=MIC_COUNT, radius=0.035, rms_floor=30):
        self.mic_count = mic_count
        self.rms_floor = rms_floor
        step = 360 / mic_count * (1 if clockwise else -1)
        azimuth = np.deg2rad(offset + np.arange(mic_count) * step)
        self.positions = radius * np.column_stack((np.cos(azimuth), np.sin(azimuth)))
        self.angles = np.arange(360)
        frequencies = np.fft.rfftfreq(SRP_FRAME, 1 / RATE)
        self.band = (frequencies >= 350) & (frequencies <= 4500)
        angular_frequency = 2 * np.pi * frequencies[self.band] / RATE
        phase = angular_frequency[:, None, None] * self.delays(self.angles)[None, :, :]
        self.compensation = np.exp(1j * phase).astype(np.complex64)
        self.window = np.hanning(SRP_FRAME)[:, None]
        self.history = np.zeros((12, mic_count))
        self.angle = None

    def delays(self, angles):
        radians = np.deg2rad(angles)
        directions = np.stack((np.cos(radians), np.sin(radians)), axis=-1)
        return -directions @ self.positions.T * RATE / 343.0

    def spatial_spectrum(self, microphones):
        if len(microphones) < SRP_FRAME:
            return None
        starts = np.arange(0, len(microphones) - SRP_FRAME + 1, SRP_HOP)
        frames = microphones[starts[:, None] + np.arange(SRP_FRAME)].astype(float)
        frames -= frames.mean(axis=1, keepdims=True)
        audible = np.sqrt(np.mean(frames ** 2, axis=(1, 2))) >= self.rms_floor
        if not audible.any():
            return None
        spectrum = np.fft.rfft(frames[audible] * self.window, axis=1)[:, self.band]
        magnitude = np.abs(spectrum)
        floor = np.maximum(magnitude.max(axis=1, keepdims=True) * 0.01, 1e-8)
        whitened = (spectrum / np.maximum(magnitude, floor)).astype(np.complex64)
        aligned = self.compensation @ whitened.transpose(1, 2, 0).copy()
        coherence = np.abs(aligned) ** 2 / self.mic_count ** 2
        directions = coherence.argmax(axis=1)
        peaks = coherence.max(axis=1)
        contrast = peaks - coherence.mean(axis=1)
        energy = np.mean(magnitude ** 2, axis=2).T
        valid = (peaks >= 0.72) & (contrast >= 0.20)
        weights = np.where(valid, np.sqrt(energy) * contrast, 0)
        votes = np.bincount(directions.ravel(), weights=weights.ravel(), minlength=360)
        power = np.bincount(directions.ravel(), weights=np.where(valid, energy, 0).ravel(), minlength=360)
        scores = np.convolve(np.pad(votes, 24, mode='wrap'), VOTE_KERNEL, mode='valid')
        power = np.convolve(np.pad(power, 24, mode='wrap'), VOTE_KERNEL, mode='valid')
        return scores, power

    def scan_sources(self, microphones):
        spectrum = self.spatial_spectrum(microphones)
        if spectrum is None:
            return [], []
        scores, power = spectrum
        if not scores.max():
            return [], []
        peaks = np.flatnonzero((scores > np.roll(scores, 1)) & (scores >= np.roll(scores, -1)))
        sources = []
        minimum = 0.20 * scores.max()
        for peak in sorted(peaks, key=scores.__getitem__, reverse=True):
            if len(sources) == 3 or scores[peak] < minimum:
                break
            if any(abs((peak - angle + 180) % 360 - 180) < 25 for angle in sources):
                continue
            left, middle, right = scores[(peak - 1) % 360], scores[peak], scores[(peak + 1) % 360]
            adjustment = 0.5 * (left - right) / (left - 2 * middle + right)
            sources.append(float((peak + adjustment) % 360))
        ranked = sorted(sources, key=lambda angle: power[round(angle) % 360], reverse=True)
        return ranked, np.round(scores, 2).tolist()

    def locate_sources(self, microphones):
        return self.scan_sources(microphones)[0]

    def locate(self, microphones):
        sources = self.locate_sources(microphones)
        return sources[0] if sources else None

    def steer(self, microphones, angle):
        joined = np.vstack((self.history, microphones))
        self.history = joined[-len(self.history):].copy()
        if angle is None:
            self.angle = None
            return joined[np.arange(len(microphones)) + len(self.history) - 4].mean(axis=1)
        previous = self.angle
        self.angle = angle
        result = self._beam_samples(joined, angle, len(microphones))
        if previous is not None and previous != angle:
            count = min(160, len(result))
            transition = np.arange(count) / 160
            result[:count] = (self._beam_samples(joined, previous, count) * (1 - transition)
                              + result[:count] * transition)
        return result

    def _beam_samples(self, joined, angle, count):
        times = np.arange(count)[:, None] + len(self.history) - 4 + self.delays(angle)
        lower = np.floor(times).astype(int)
        fraction = times - lower
        channels = np.arange(self.mic_count)
        before = joined[lower - 1, channels]
        first = joined[lower, channels]
        second = joined[lower + 1, channels]
        after = joined[lower + 2, channels]
        aligned = (first + 0.5 * fraction * (second - before + fraction * (
            2 * before - 5 * first + 4 * second - after + fraction * (
                3 * (first - second) + after - before))))
        return aligned.mean(axis=1)

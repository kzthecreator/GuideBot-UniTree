import numpy as np

from .array import MIC_COUNT, RATE


FRAME = 512
HOP = 128
LATENCY = FRAME - HOP


class FrequencyBeam:
    def __init__(self, array, angle):
        self.steering = self.steering_for(array, angle)
        self.window = np.sqrt(np.hanning(FRAME + 1)[:-1] / 2)
        self.pending = np.zeros((LATENCY, self.steering.shape[1]))
        self.overlap = np.zeros(FRAME)

    @staticmethod
    def steering_for(array, angle):
        frequency = np.fft.rfftfreq(FRAME)
        steering = np.exp(-2j * np.pi * frequency[:, None] * array.delays(angle))
        steering[-1] = steering[-1].real
        return steering

    def process(self, microphones):
        joined = np.vstack((self.pending, microphones))
        frame_count = (len(joined) - LATENCY) // HOP
        output = np.empty(frame_count * HOP)
        for start in range(0, len(output), HOP):
            frame = joined[start:start + FRAME]
            spectrum = np.fft.rfft(frame * self.window[:, None], axis=0)
            filtered = self.filter_spectrum(spectrum)
            self.overlap += np.fft.irfft(filtered, n=FRAME) * self.window
            output[start:start + HOP] = self.overlap[:HOP]
            self.overlap[:-HOP] = self.overlap[HOP:]
            self.overlap[-HOP:] = 0
        self.pending = joined[len(output):].copy()
        return output

    def weights_for(self, covariance):
        weights = np.linalg.solve(covariance, self.steering[:, :, None])[..., 0]
        response = np.sum(weights.conj() * self.steering, axis=1).real
        return weights.conj() / response[:, None]


class MVDRBeam(FrequencyBeam):
    def __init__(self, array, angle):
        super().__init__(array, angle)
        self.covariance = np.zeros((len(self.steering), MIC_COUNT, MIC_COUNT), dtype=complex)
        self.identity = np.eye(MIC_COUNT)
        self.decay = np.exp(-HOP / (RATE * 0.4))

    def filter_spectrum(self, spectrum):
        self.covariance *= self.decay
        self.covariance += (1 - self.decay) * spectrum[:, :, None] * spectrum[:, None, :].conj()
        power = self.covariance.trace(axis1=1, axis2=2).real / MIC_COUNT
        loading = np.maximum(0.1 * power, 1e-8)
        matrix = self.covariance + loading[:, None, None] * self.identity
        return np.sum(self.weights_for(matrix) * spectrum, axis=1)


class SuperdirectiveBeam(FrequencyBeam):
    def __init__(self, array, angle):
        super().__init__(array, angle)
        distances = np.linalg.norm(array.positions[:, None] - array.positions[None, :], axis=-1)
        frequency = np.fft.rfftfreq(FRAME, 1 / RATE)
        diffuse = np.sinc(2 * frequency[:, None, None] * distances / 343)
        self.matrix = diffuse + 0.1 * np.eye(len(array.positions))
        self.weights = self.weights_for(self.matrix)

    def aim(self, array, angle):
        self.steering = self.steering_for(array, angle)
        self.weights = self.weights_for(self.matrix)

    def filter_spectrum(self, spectrum):
        return np.sum(self.weights * spectrum, axis=1)


class LCMVBeam(MVDRBeam):
    def __init__(self, array, angle, null_angle):
        super().__init__(array, angle)
        interference = self.steering_for(array, null_angle)
        self.constraints = np.stack((self.steering, interference), axis=-1)
        singular_values = np.linalg.svd(self.constraints, compute_uv=False)
        self.separable = singular_values[:, 1] >= 0.08 * singular_values[:, 0]
        self.response = np.broadcast_to([[1.0], [0.0]], (np.count_nonzero(self.separable), 2, 1))

    def weights_for(self, covariance):
        weights = super().weights_for(covariance)
        constraints = self.constraints[self.separable]
        inverse = np.linalg.solve(covariance[self.separable], constraints)
        gram = constraints.conj().transpose(0, 2, 1) @ inverse
        weights[self.separable] = (inverse @ np.linalg.solve(gram, self.response))[..., 0].conj()
        return weights

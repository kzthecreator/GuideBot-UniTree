"""Experimental local wake-word matching with a fixed noise profile."""
import re

import numpy as np
from scipy.signal import butter, istft, sosfilt, stft

from .array import RATE


class FuzzyWakeDetector:
    calibration_samples = round(1.7 * RATE)
    window_samples = 8 * RATE

    def __init__(self, model_path):
        import torch
        from funasr import AutoModel

        if not (model_path / 'model.pt').is_file():
            raise ValueError('找不到 SenseVoiceSmall 模型，请检查 --asr-model。')
        self.model = AutoModel(model=str(model_path), disable_update=True,
                               device='cuda:0' if torch.cuda.is_available() else 'cpu')
        self.bandpass = butter(3, [250, 5500], fs=RATE, btype='bandpass', output='sos')
        self.noise = None

    def detect(self, samples):
        signal = sosfilt(self.bandpass, samples.astype(float))
        _, times, spectrum = stft(signal, RATE, nperseg=512, noverlap=384)
        if self.noise is None:
            self.noise = np.mean(abs(spectrum[:, times < 1.7]) ** 2, axis=1)[:, None]
        gain = np.maximum(.03, 1 - .75 * self.noise / (abs(spectrum) ** 2 + 1e-8)) ** .7
        _, enhanced = istft(spectrum * gain, RATE, nperseg=512, noverlap=384)
        pcm = np.clip(enhanced[:len(samples)] * 8, -32768, 32767)
        result = self.model.generate(input=pcm.astype(np.float32) / 32768,
                                     language='zh', use_itn=True, disable_pbar=True)
        transcript = re.sub(r'<\|.*?\|>', '', result[0]['text']) if result else ''
        matches = re.findall(r'小[\u4e00-\u9fff]?同学', transcript)
        return transcript, matches

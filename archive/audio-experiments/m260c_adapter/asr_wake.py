"""Run local hotword ASR off the audio capture thread."""

from concurrent.futures import ThreadPoolExecutor

import numpy as np

from .array import RATE


class ASRWakeDetector:
    window = RATE * 3 // 2

    def __init__(self, model_path):
        import torch
        from funasr import AutoModel

        if not (model_path / 'model.pt').is_file():
            raise ValueError(f'找不到 SeACo-Paraformer 模型：{model_path}')
        self.model = AutoModel(model=str(model_path), disable_update=True,
                               device='cuda:0' if torch.cuda.is_available() else 'cpu')
        self.pending = np.empty(0, dtype='<i2')
        self.job = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        try:
            self.pool.submit(self._recognize, np.zeros(self.window, dtype='<i2')).result()
        except BaseException:
            self.close()
            raise

    def _recognize(self, samples):
        result = self.model.generate(input=samples.astype(np.float32) / 32768,
                                     hotword='小创', disable_pbar=True)
        return bool(result and '小创' in ''.join(result[0]['text'].split()))

    def detect(self, samples):
        if self.job is not None and self.job.done():
            hit = self.job.result()
            self.job = None
            if hit:
                return True
        self.pending = np.concatenate((self.pending, samples))[-2 * self.window:]
        if self.job is None and len(self.pending) >= self.window:
            self.job = self.pool.submit(self._recognize, self.pending[:self.window])
            self.pending = self.pending[self.window:]
        return False

    def reset(self):
        self.pending = self.pending[:0]

    def close(self):
        self.pool.shutdown(wait=True)

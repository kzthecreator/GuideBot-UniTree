from pathlib import Path

import numpy as np

from .array import RATE, pcm16


MODEL = Path.home() / '.local/share/guidebot/archive/sherpa-keyword-spotting/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01'
KEYWORD_PATH = Path(__file__).with_name('legacy_wake_words.txt')
KEYWORD = '小创小创'


class WakeDetector:
    def __init__(self, model, keywords, threshold, *, score=1.0, paths=4):
        import sherpa_onnx

        network = {part: str(model / f'{part}-epoch-12-avg-2-chunk-16-left-64.onnx')
                   for part in ('encoder', 'decoder', 'joiner')}
        tokens = model / 'tokens.txt'
        for path in (tokens, keywords, *map(Path, network.values())):
            if not path.is_file():
                raise ValueError(f'本地唤醒缺少文件 {path}')
        self.spotter = sherpa_onnx.KeywordSpotter(
            tokens=str(tokens), keywords_file=str(keywords), keywords_threshold=threshold,
            keywords_score=score, max_active_paths=paths, num_threads=1, **network,
        )
        self.reset()

    def reset(self):
        self.stream = self.spotter.create_stream()

    def close(self):
        self.stream = None
        self.spotter = None

    def detect(self, samples):
        self.stream.accept_waveform(RATE, np.asarray(samples, dtype=np.float32) / 32768)
        while self.spotter.is_ready(self.stream):
            self.spotter.decode_stream(self.stream)
            if self.spotter.get_result(self.stream) == KEYWORD:
                return True
        return False

class WakeTestDetector(WakeDetector):
    """Buffer PCM into fixed-size blocks for the tuned detector."""

    def __init__(self, model, keywords, threshold, *, frame_samples=RATE // 50):
        self.frame_samples = frame_samples
        super().__init__(model, keywords, threshold, score=7, paths=24)

    def reset(self):
        super().reset()
        self.pending = np.empty(0, dtype='<i2')

    def detect(self, samples):
        self.pending = np.concatenate((self.pending, samples))
        frame_samples = self.frame_samples
        while len(self.pending) >= frame_samples:
            frame = self.pending[:frame_samples]
            self.pending = self.pending[frame_samples:]
            if super().detect(pcm16(frame.astype(np.float32) * 2)):
                return True
        return False

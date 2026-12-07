"""Archived Sherpa keyword detector from workspace.main."""

from pathlib import Path

import numpy as np
import sherpa_onnx

ROOT = Path(__file__).resolve().parent
MODEL = Path.home() / ".local/share/guidebot/archive/sherpa-keyword-spotting/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01"
MIC_RATE = 16000


class WakeWord:
    def __init__(self, threshold):
        suffix = "-epoch-12-avg-2-chunk-16-left-64.onnx"
        paths = {part: str(MODEL / (part + suffix))
                 for part in ("encoder", "decoder", "joiner")}
        tokens = MODEL / "tokens.txt"
        if not all(Path(path).is_file() for path in [tokens, *paths.values()]):
            raise RuntimeError("缺少本地唤醒模型，请按 README 下载模型")
        self.spotter = sherpa_onnx.KeywordSpotter(
            tokens=str(tokens), keywords_file=str(ROOT / "wake_words.txt"),
            keywords_threshold=threshold, num_threads=1, **paths
        )
        self.reset()

    def reset(self):
        self.stream = self.spotter.create_stream()

    def detect(self, pcm):
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        self.stream.accept_waveform(MIC_RATE, samples)
        while self.spotter.is_ready(self.stream):
            self.spotter.decode_stream(self.stream)
            if self.spotter.get_result(self.stream):
                self.reset()
                return True
        return False

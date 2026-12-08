"""Sentence endpoint decisions only; uploaded PCM is never modified."""
import os
from pathlib import Path

import numpy as np


DEFAULT_MODEL = Path.home()/'.local/share/guidebot/deps/seed-duplex-models/silero_vad.onnx'


class SpeechEndpoint:
    """Silero streaming VAD: 250 ms speech, 500 ms silence, 30 s cap."""
    def __init__(self, *, silence_s=.5, max_speech_s=30, threshold=.5, min_speech_s=.25):
        if not 0 < threshold < 1 or not 0 < min_speech_s <= max_speech_s or not 0 < silence_s <= 10:
            raise ValueError('Invalid local VAD parameters')
        import sherpa_onnx
        model = Path(os.getenv('GUIDEBOT_VAD_MODEL', str(DEFAULT_MODEL)))
        if not model.is_file():
            raise ValueError('找不到本地判停模型，请设置 GUIDEBOT_VAD_MODEL：'+str(model))
        config = sherpa_onnx.VadModelConfig()
        config.sample_rate = 16000
        config.num_threads = 1
        config.silero_vad.model = str(model)
        config.silero_vad.threshold = threshold
        config.silero_vad.min_speech_duration = min_speech_s
        config.silero_vad.min_silence_duration = silence_s
        config.silero_vad.max_speech_duration = max_speech_s
        self.vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=60)
        self.reset()

    def reset(self):
        self.vad.reset()
        self.pending = bytearray()
        self.samples = 0
        self.started = False
        self.ended = False

    def accept(self, pcm):
        """Return one endpoint only after all supplied PCM has been uploaded."""
        if self.ended:
            return False
        self.samples += len(pcm)//2
        self.pending.extend(pcm)
        while len(self.pending) >= 1024:
            chunk = bytes(self.pending[:1024])
            del self.pending[:1024]
            self.vad.accept_waveform(np.frombuffer(chunk, '<i2').astype(np.float32)/32768)
            self.started = self.started or self.vad.is_speech_detected()
            if not self.vad.empty():
                self.ended = True
                return True
        return False

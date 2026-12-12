"""Run local hotword ASR off the audio capture thread."""

import logging
import re
from pathlib import Path
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from GuideBot.conversation.processing.agc2 import AGC2
from GuideBot.conversation.processing.endpoint import SpeechEndpoint

from GuideBot.robot.audio.m260c.array import RATE


DEFAULT_ASR = Path.home() / '.local/share/guidebot/deps/SeACo'


class HotwordLogFilter(logging.Filter):
    def filter(self, record):
        if record.levelno != logging.INFO or "/funasr/models/" not in record.pathname:
            return True
        message = record.getMessage()
        return message != "Attempting to parse hotwords as str..." and not message.startswith("Hotword list: ")


HOTWORD_LOG_FILTER = HotwordLogFilter()


class ASRWakeDetector:
    window = RATE * 2
    hop = RATE
    max_keyword_gap_ms = None

    def __init__(self, model_path, keywords=('小创',), model=None, *, hotwords=None, max_keyword_gap_ms=None):
        import torch
        from funasr import AutoModel

        if not (model_path / 'model.pt').is_file():
            raise ValueError(f'找不到 SeACo-Paraformer 模型：{model_path}')
        logging.getLogger().addFilter(HOTWORD_LOG_FILTER)
        self.keywords = tuple(dict.fromkeys(keywords))
        if not self.keywords or any(not word for word in self.keywords):
            raise ValueError('Wake keywords cannot be empty')
        self.pattern = re.compile('|'.join(re.escape(word) for word in self.keywords))
        self.hotwords = hotwords or ' '.join(
            dict.fromkeys([*self.keywords, *(word+word for word in self.keywords)])
        )
        self.max_keyword_gap_ms = max_keyword_gap_ms
        self.model = model if model is not None else AutoModel(model=str(model_path), disable_update=True,
                               device='cuda:0' if torch.cuda.is_available() else 'cpu', ncpu=1)
        self.pending = np.empty(0, dtype='<i2')
        self.job = None
        self.completed_ms = []
        self.skipped_windows = 0
        self.window_submitted = False
        self.pending_start = 0
        self.previous_span = None
        self.last_hits_ms = []
        self.trace = None
        self.vad = SpeechEndpoint(threshold=.10, min_speech_s=.15)
        self.vad_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wake-vad")
        self.pool = ThreadPoolExecutor(max_workers=1)
        try:
            silence = np.zeros(self.window, dtype='<i2')
            warmup = self.vad_pool.submit(self._contains_speech, silence)
            if model is None:
                self.pool.submit(self._recognize, silence).result()
            warmup.result()
        except BaseException:
            self.close()
            raise

    def _recognize(self, samples):
        return bool(self._recognize_spans(samples))

    def _recognize_spans(self, samples, sample_offset=None):
        result = self.model.generate(input=samples.astype(np.float32) / 32768,
                                     hotword=self.hotwords, disable_pbar=True)
        if not result:
            return []
        text = result[0]['text']
        if self.trace is not None:
            self.trace('asr.transcript', sample_offset=sample_offset, text=text)
        tokens = text.split()
        timestamps = result[0].get('timestamp') or []
        if len(tokens) != len(timestamps):
            tokens = list(''.join(tokens))
        matches = list(self.pattern.finditer(''.join(tokens)))
        if not matches:
            return []
        if len(tokens) != len(timestamps) or (
            self.max_keyword_gap_ms is not None and not all(
                isinstance(pair, (list, tuple)) and len(pair) == 2
                and all(isinstance(value, (int, float)) for value in pair)
                and 0 <= pair[0] <= pair[1] <= len(samples) * 1000 / RATE
                for pair in timestamps
            )
        ):
            if self.trace is not None and self.max_keyword_gap_ms is not None:
                self.trace('asr.wake_timestamp_fallback', sample_offset=sample_offset)
            return [(0, len(samples) * 1000 / RATE)]
        spans = []
        offsets = np.cumsum([len(token) for token in tokens])
        for match in matches:
            # Map character offsets back to timestamped tokens, including Latin tokens.
            first, last = np.searchsorted(offsets, [match.start(), match.end()-1], side='right')
            if self.max_keyword_gap_ms is not None:
                gap_ms = max((
                    timestamps[index + 1][0] - timestamps[index][1]
                    for index in range(first, last)
                ), default=0)
                if gap_ms > self.max_keyword_gap_ms:
                    if self.trace is not None:
                        self.trace('asr.wake_gap_rejected', sample_offset=sample_offset,
                                   gap_ms=gap_ms, limit_ms=self.max_keyword_gap_ms)
                    continue
            left, right = timestamps[first][0], timestamps[last][1]
            if spans and left <= spans[-1][1] + 120:
                spans[-1] = (spans[-1][0], max(spans[-1][1], right))
            else:
                spans.append((left, right))
        return spans

    def _contains_speech(self, samples):
        self.vad.reset()
        self.vad.accept(samples.tobytes())
        return self.vad.started

    def _recognize_window(self, samples, start, apply_agc=False):
        started = time.monotonic()
        cpu = time.thread_time()
        if apply_agc:
            agc = AGC2()
            try:
                samples = np.frombuffer(agc.process(samples.tobytes()), '<i2')
            finally:
                agc.close()
        offset = start * 1000 / RATE
        asr_started = time.monotonic()
        vad = self.vad_pool.submit(self._contains_speech, samples)
        try:
            spans = [(offset + left, offset + right) for left, right in
                     self._recognize_spans(samples, sample_offset=start)]
        finally:
            asr_finished = time.monotonic()
            has_speech = vad.result()
        if spans and not has_speech and self.trace is not None:
            self.trace('asr.wake_vad_rejected', sample_offset=start)
        if not has_speech:
            spans = []
        if self.trace is not None:
            self.trace('asr.finished', started, sample_offset=start, agc_ms=(asr_started-started)*1000,
                       asr_ms=(asr_finished-asr_started)*1000,
                       thread_cpu_ms=(time.thread_time()-cpu)*1000, hits=len(spans))
        return spans, (time.monotonic() - started) * 1000

    def _consume(self):
        spans, elapsed = self.job.result()
        self.job = None
        self.completed_ms.append(elapsed)
        self.last_hits_ms = []
        for left, right in spans:
            if self.previous_span and left <= self.previous_span[1] + 120:
                self.previous_span = (self.previous_span[0], max(self.previous_span[1], right))
                continue
            self.previous_span = (left, right)
            self.last_hits_ms.append((left, right))
        if self.last_hits_ms and self.trace is not None and self.max_keyword_gap_ms is not None:
            self.trace('asr.wake_confirmed', spans_ms=self.last_hits_ms)
        return len(self.last_hits_ms)

    def detect(self, samples, *, apply_agc=False):
        """Feed enhanced PCM in sample order."""
        self.pending = np.concatenate((self.pending, samples))
        available = len(self.pending)
        hit = self._consume() if self.job is not None and self.job.done() else False
        # Keep the latest complete window if inference falls behind by a full hop.
        skipped = max(0, (available - self.window) // self.hop)
        if skipped:
            if self.trace is not None:
                self.trace('asr.skipped', sample_offset=self.pending_start, windows=skipped)
            self.skipped_windows += skipped
            discard = skipped * self.hop
            self.pending = self.pending[discard:]
            self.pending_start += discard
            available -= discard
        if self.job is None and available >= self.window:
            if self.trace is not None:
                self.trace('asr.submitted', sample_offset=self.pending_start, samples=self.window)
            self.job = self.pool.submit(
                self._recognize_window, self.pending[:self.window].copy(), self.pending_start, apply_agc,
            )
            self.pending = self.pending[self.hop:]
            self.pending_start += self.hop
            self.window_submitted = True
        return hit

    def flush(self):
        hits = int(self._consume()) if self.job is not None else 0
        flushed = list(self.last_hits_ms) if hits else []
        overlap = self.window - self.hop if self.window_submitted else 0
        while len(self.pending) > overlap:
            samples = np.pad(self.pending[:self.window], (0, max(0, self.window - len(self.pending))))
            self.job = self.pool.submit(self._recognize_window, samples, self.pending_start)
            hits += self._consume()
            flushed.extend(self.last_hits_ms)
            self.pending = self.pending[self.hop:]
            self.pending_start += self.hop
            overlap = self.window - self.hop
        self.reset()
        self.last_hits_ms = flushed
        return hits

    def discontinuity(self, missing_samples):
        """Start a new window, retaining the complete job before this boundary.

        Called in audio queue order on the detection thread. Every submitted
        job owns a complete copy of audio preceding this boundary. Clearing
        pending overlap prevents any later window from crossing the gap.
        Mode/playback transitions still use reset(), which cancels eligibility.
        """
        self.pending_start += len(self.pending) + missing_samples
        self.pending = self.pending[:0]
        self.last_hits_ms = []
        self.window_submitted = False
        if self.trace is not None:
            self.trace('asr.discontinuity', sample_offset=self.pending_start,
                       missing_samples=missing_samples, retained_job=self.job is not None)

    def reset(self):
        self.pending_start += len(self.pending)
        self.pending = self.pending[:0]
        self.last_hits_ms = []
        self.window_submitted = False
        if self.job is not None:
            self.job.cancel()
            self.job = None

    def close(self):
        self.pool.shutdown(wait=True)
        self.vad_pool.shutdown(wait=True)

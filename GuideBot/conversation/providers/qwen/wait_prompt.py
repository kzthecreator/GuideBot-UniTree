"""Queue a prerecorded prompt when the consultant response is slow."""
import asyncio
import uuid
import wave

from websockets.exceptions import WebSocketException

from GuideBot.configuration import REPO
from GuideBot.conversation.processing.endpoint import SpeechEndpoint


class ConsultantWaitPrompt:
    def __init__(self, speaker, report, delay=3.0, *, language_stream=None):
        self.speaker = speaker
        self.report = report
        self.delay = delay
        self.language_stream = language_stream
        self.stream = language_stream() if language_stream else None
        self.streaming = False
        self.preroll = bytearray()
        self.language_task = None
        self.language = None
        self.deadline = None
        self.item = None
        self.endpoint = None
        self.playback_id = None
        self.played = False
        self.vad = None
        try:
            self.vad = SpeechEndpoint()
        except (ImportError, OSError, ValueError, RuntimeError):
            self.report('qwen.wait_vad_unavailable', '本地语音检测不可用，等待提示按云端判停计时。')

    def accept_audio(self, pcm, now):
        if self.vad is None or self.played:
            return
        if self.language_stream is not None:
            self.preroll.extend(pcm)
            del self.preroll[:-16000]  # 500 ms, including the local VAD onset delay.
        ended = self.vad.accept(pcm)
        if self.language_stream is not None and (self.vad.started or ended) and not self.streaming:
            if self.language_task is not None:
                self._clear_language()
            if self.stream is None and self.language_stream is not None:
                self.stream = self.language_stream()
            self.streaming = True
            if self.stream is not None:
                self.stream.append(self.preroll)
        elif self.streaming and self.stream is not None:
            self.stream.append(pcm)
        if ended:
            segment = self.vad.vad.front
            trailing = max(0, self.vad.samples - segment.start - len(segment.samples)) / 16000
            self.deadline = getattr(pcm, 'capture_received_at', None) or now
            self.deadline += self.delay - trailing
            if self.stream is not None:
                self.language_task = asyncio.create_task(self._recognize(self.stream, now))
            self.streaming = False
            self.preroll.clear()
            self.vad.reset()
        elif self.vad.started:
            self.deadline = None

    async def _recognize(self, stream, started):
        try:
            language = await stream.finish()
        except (OSError, RuntimeError, ValueError, asyncio.TimeoutError, WebSocketException):
            language = None
        self.language = language
        self.report('qwen.wait_language', '等待提示语种识别完成。',
                    language=language, elapsed_s=round(asyncio.get_running_loop().time() - started, 3))

    def _clear_language(self):
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        self.streaming = False
        if self.language_task is not None:
            self.language_task.cancel()
            self.language_task = None
        self.language = None

    def observe(self, event, now):
        kind, item = event['type'], event.get('item_id')
        if kind == 'conversation.item.input_audio_transcription.started':
            self.endpoint = None
        elif kind == 'input_audio_buffer.speech_stopped' and event.get('reason') != 'turn_invalid':
            self.endpoint = (item, now)
        elif kind in {'input_audio_buffer.committed', 'qwen.invalid_turn_recovery_started'}:
            if item and item != self.item:
                self.item = item
                started = self.endpoint[1] if self.endpoint and self.endpoint[0] == item else now
                if self.deadline is None and not self.played:
                    self.deadline = started + self.delay
                self.endpoint = None
        elif kind == 'response.output_audio.delta' and event.get('delta'):
            self.deadline = None
            self._clear_language()
        elif kind in {'response.output_audio.done', 'qwen.final_asr_retry_started'}:
            self.deadline = None
            self.played = False
            self._clear_language()
            if self.vad is not None:
                self.vad.reset()
                self.preroll.clear()
                if self.language_stream is not None:
                    self.stream = self.language_stream()

    def tick(self, now):
        if self.deadline is None or now < self.deadline:
            return
        self.played = True
        elapsed = now - self.deadline + self.delay
        self.deadline = None
        language = self.language
        self._clear_language()
        filename = 'audio.wav'
        if self.language_stream is not None:
            filename = {'zh': 'audio.wav', 'en': 'en.wav', 'yue': 'yue.wav'}.get(language, 'tone.wav')
        try:
            with wave.open(str(REPO/'assets/audio/consultant_wait'/filename), 'rb') as audio:
                if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 16000):
                    raise wave.Error('Expected mono PCM16 at 16 kHz')
                pcm = audio.readframes(audio.getnframes())
                if not pcm or len(pcm) % 2:
                    raise wave.Error('Invalid PCM length')
        except (OSError, wave.Error, EOFError):
            self.report('qwen.wait_prompt_unavailable', '等待提示音频不可用。')
            return
        self.playback_id = 'consultant-wait-' + uuid.uuid4().hex
        self.speaker.feed_pcm16(self.playback_id, pcm)
        self.speaker.finish(self.playback_id)
        self.report('qwen.wait_prompt', '已排入联网搜索提示音频。',
                    elapsed_s=round(elapsed, 3), language=language, asset=filename, response_id=self.playback_id)

    def close(self):
        self._clear_language()
        if self.playback_id in self.speaker.pending_response_ids():
            self.speaker.cancel(self.playback_id, 'consultant_wait_turn_ended')

    def blocks_microphone(self):
        if self.playback_id is None:
            return False
        if self.playback_id in self.speaker.pending_response_ids() or self.speaker.is_playing():
            return True
        self.playback_id = None
        return False

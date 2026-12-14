"""Stream the current utterance to Qwen-ASR-Realtime for language detection."""
import asyncio
import base64
import json
import re
from urllib.parse import urlencode, urlsplit, urlunsplit

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException


def detected_language(event):
    language = event.get('language')
    # ASR can label Cantonese as zh even when it preserves Cantonese wording.
    if language == 'zh' and re.search(
        r'冇|唔|喺|嘅|佢|咗|咁|乜嘢|点样|點樣|呢度|嗰度|吓先|下先[。！!?？\s]*$',
        event.get('transcript', ''),
    ):
        return 'yue'
    return language


class LanguageStream:
    """Preconnect without microphone I/O; never block the main audio loop."""
    def __init__(self, dialogue_url, secret):
        url = urlsplit(dialogue_url)
        self.url = urlunsplit(url._replace(query=urlencode({'model': 'qwen3-asr-flash-realtime'})))
        self.secret = secret
        self.queue = asyncio.Queue(maxsize=256)
        self.task = asyncio.create_task(self._run())

    def append(self, pcm):
        if self.task.done():
            return
        try:
            self.queue.put_nowait(bytes(pcm))
        except asyncio.QueueFull:
            # A stalled connection must not grow memory or delay the question.
            self.close()

    async def finish(self):
        try:
            if self.task.cancelled():
                return None
            if not self.task.done():
                self.queue.put_nowait(None)
            return await asyncio.wait_for(self.task, 5)
        except (asyncio.QueueFull, asyncio.TimeoutError):
            self.close()
            return None

    def close(self):
        self.task.cancel()

    async def _send(self, socket):
        while True:
            pcm = await self.queue.get()
            if pcm is None:
                await socket.send('{"type":"input_audio_buffer.commit"}')
                return
            await socket.send(json.dumps({
                'type': 'input_audio_buffer.append',
                'audio': base64.b64encode(pcm).decode('ascii'),
            }))

    async def _run(self):
        sender = None
        try:
            async with connect(self.url, additional_headers={'Authorization': 'Bearer ' + self.secret},
                               open_timeout=2, close_timeout=.2) as socket:
                await socket.send(json.dumps({
                    'type': 'session.update',
                    'session': {'input_audio_format': 'pcm', 'sample_rate': 16000,
                                'input_audio_transcription': {}, 'turn_detection': None},
                }))
                sender = asyncio.create_task(self._send(socket))
                async for message in socket:
                    event = json.loads(message)
                    if event['type'] in {'error', 'conversation.item.input_audio_transcription.failed'}:
                        return None
                    if event['type'] == 'conversation.item.input_audio_transcription.completed':
                        return detected_language(event)
        except (OSError, RuntimeError, ValueError, asyncio.TimeoutError, WebSocketException):
            return None
        finally:
            if sender is not None:
                sender.cancel()
                await asyncio.gather(sender, return_exceptions=True)

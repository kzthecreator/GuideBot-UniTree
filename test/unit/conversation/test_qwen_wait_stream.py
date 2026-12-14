"""Language recognition uploads before endpoint, without real audio or cloud."""
import asyncio
import base64
import json
import unittest
from unittest.mock import Mock, patch

from GuideBot.conversation.providers.qwen.wait_asr import LanguageStream
from GuideBot.conversation.providers.qwen.wait_prompt import ConsultantWaitPrompt


class Socket:
    def __init__(self):
        self.sent = []
        self.events = asyncio.Queue()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def send(self, message):
        event = json.loads(message)
        self.sent.append(event)
        if event['type'] == 'input_audio_buffer.commit':
            await self.events.put(json.dumps({
                'type': 'conversation.item.input_audio_transcription.completed',
                'language': 'zh', 'transcript': '呢度有乜嘢？'}))

    def __aiter__(self):
        return self

    async def __anext__(self):
        return await self.events.get()


class VAD:
    def __init__(self):
        self.started = False
        self.samples = 0
        self.vad = self
        self.front = type('Segment', (), {'start': 0, 'samples': [0] * 160})()

    def accept(self, pcm):
        self.samples += len(pcm) // 2
        self.started = self.samples >= 320
        return self.samples >= 640

    def reset(self):
        self.samples = 0
        self.started = False


class StreamingTests(unittest.IsolatedAsyncioTestCase):
    async def settle(self):
        for _ in range(12):
            await asyncio.sleep(0)

    async def test_preconnect_stream_before_endpoint_and_cantonese_result(self):
        socket = Socket()
        with patch('GuideBot.conversation.providers.qwen.wait_asr.connect', return_value=socket), \
             patch('GuideBot.conversation.providers.qwen.wait_prompt.SpeechEndpoint', VAD):
            prompt = ConsultantWaitPrompt(Mock(pending_response_ids=lambda: []), lambda *a, **k: None,
                language_stream=lambda: LanguageStream('wss://example/realtime', 'secret'))
            await self.settle()
            self.assertEqual([e['type'] for e in socket.sent], ['session.update'])
            chunks = [bytes([i, 0]) * 160 for i in range(4)]
            prompt.accept_audio(chunks[0], 1)
            prompt.accept_audio(chunks[1], 1.01)
            await self.settle()
            self.assertEqual(socket.sent[-1]['type'], 'input_audio_buffer.append')
            self.assertIsNone(prompt.language_task)
            prompt.accept_audio(chunks[2], 1.02)
            prompt.accept_audio(chunks[3], 1.03)
            await self.settle()
            self.assertEqual(prompt.language, 'yue')
            uploaded = b''.join(base64.b64decode(e['audio']) for e in socket.sent if 'audio' in e)
            self.assertEqual(uploaded, b''.join(chunks))
            self.assertEqual(socket.sent[-1]['type'], 'input_audio_buffer.commit')
            # A renewed utterance must discard the old result and start a fresh stream.
            prompt.accept_audio(chunks[0], 2)
            prompt.accept_audio(chunks[1], 2.01)
            self.assertIsNone(prompt.language)
            self.assertIsNone(prompt.deadline)
            self.assertTrue(prompt.streaming)
            prompt.close()
            await self.settle()

    async def test_transport_failure_returns_unknown(self):
        with patch('GuideBot.conversation.providers.qwen.wait_asr.connect', side_effect=OSError):
            stream = LanguageStream('wss://example/realtime', 'secret')
            await self.settle()
            self.assertIsNone(await stream.finish())

    async def test_reply_cancels_preconnection(self):
        socket = Socket()
        with patch('GuideBot.conversation.providers.qwen.wait_asr.connect', return_value=socket), \
             patch('GuideBot.conversation.providers.qwen.wait_prompt.SpeechEndpoint', VAD):
            prompt = ConsultantWaitPrompt(Mock(pending_response_ids=lambda: []), lambda *a, **k: None,
                language_stream=lambda: LanguageStream('wss://example/realtime', 'secret'))
            stream = prompt.stream
            await self.settle()
            prompt.observe({'type': 'response.output_audio.delta', 'delta': 'audio'}, 1)
            await self.settle()
            self.assertTrue(stream.task.cancelled())
            self.assertIsNone(prompt.stream)
            self.assertIsNone(prompt.deadline)

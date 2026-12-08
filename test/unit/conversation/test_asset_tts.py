"""File synthesis collection validates completion without connecting to a provider."""
import asyncio
import base64
import io
import json
import unittest
import wave
from unittest.mock import AsyncMock
from GuideBot.conversation.tts import collect


class AssetTTSTests(unittest.TestCase):
    def test_complete_pcm_is_wrapped_as_mono_24k(self):
        audio=b'\x01\x00'*8
        receive=AsyncMock(side_effect=[json.dumps(dict(type='response.output_audio.delta',delta=base64.b64encode(audio).decode())),
                                     json.dumps(dict(type='response.output_audio.done',status='completed'))])
        data=asyncio.run(collect(receive))
        with wave.open(io.BytesIO(data)) as stream:
            self.assertEqual((stream.getnchannels(),stream.getsampwidth(),stream.getframerate()),(1,2,24000))
            self.assertEqual(stream.readframes(stream.getnframes()),audio)

    def test_partial_tts_is_not_published_as_complete_recording(self):
        receive=AsyncMock(side_effect=[json.dumps(dict(type='response.output_audio.delta',delta='AQA=')),
                                     json.dumps(dict(type='response.output_audio.done',status='incomplete'))])
        with self.assertRaisesRegex(RuntimeError,'did not complete'):asyncio.run(collect(receive))

    def test_empty_tts_is_rejected(self):
        receive=AsyncMock(return_value=json.dumps(dict(type='response.output_audio.done')))
        with self.assertRaisesRegex(RuntimeError,'no audio'):asyncio.run(collect(receive))

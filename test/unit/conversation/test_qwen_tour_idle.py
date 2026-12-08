"""Replay Qwen's idle error through real receive/reconnect policy, offline."""
import asyncio
from contextlib import asynccontextmanager
import json
import queue
import threading
import unittest
from unittest.mock import AsyncMock, Mock
from types import SimpleNamespace

from GuideBot.conversation.providers.qwen.session import QwenM260CSession


class QwenTourIdleTests(unittest.TestCase):
    def session(self, idle_after_reply=True):
        s = QwenM260CSession.__new__(QwenM260CSession)
        s.secret = 'fixture-secret'
        s.stopping = threading.Event()
        s.ready = threading.Event(); s.ready.set()
        s.microphone_suspended = threading.Event()
        s.idle_after_reply = idle_after_reply
        s.input_queue = queue.Queue()
        s._discard_microphone = Mock()
        s._set_audio_mode = Mock()
        s._initial_dialog_state = Mock(return_value='wake')
        s.speaker = Mock()
        s.active = set()
        s._finish_question = AsyncMock()
        s.report = Mock()
        s.on_event = Mock()
        s._listen = AsyncMock()
        s.question_timeout_s = None
        return s

    def test_idle_timeout_during_narration_reconnects_without_touching_playback(self):
        async def run():
            s = self.session()
            attempts = []
            error = json.dumps(dict(type='error',error=dict(code='response_idle_timeout',
                message='Your session was closed because no response was generated for 180 seconds.')))
            @asynccontextmanager
            async def connection():
                attempts.append(1)
                if len(attempts) == 1:
                    yield SimpleNamespace(recv=AsyncMock(return_value=error))
                else:
                    s.stopping.set()
                    yield SimpleNamespace(recv=AsyncMock())
            s._connected_dialog = connection
            await s._dialogue()
            self.assertEqual(len(attempts),2)
            s.speaker.interrupt.assert_not_called()
            s._finish_question.assert_not_awaited()
            s.on_event.assert_not_called()
        asyncio.run(run())

    def test_idle_error_during_question_is_not_silently_restarted(self):
        async def run():
            s = self.session()
            s._initial_dialog_state = Mock(return_value='listen')
            error = json.dumps(dict(type='error',error=dict(code='response_idle_timeout')))
            @asynccontextmanager
            async def connection():
                yield SimpleNamespace(recv=AsyncMock(return_value=error))
            s._connected_dialog = connection
            with self.assertRaises(RuntimeError):
                await s._dialogue()
            s._finish_question.assert_not_awaited()
        asyncio.run(run())

    def test_other_provider_errors_remain_fatal_and_redacted(self):
        s = self.session()
        with self.assertRaises(RuntimeError) as result:
            s._decode(json.dumps(dict(type='error',error=dict(code='invalid_api_key',message=s.secret))))
        self.assertNotIn(s.secret,str(result.exception))

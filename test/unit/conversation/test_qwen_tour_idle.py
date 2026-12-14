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
from GuideBot.conversation.m260c import M260CSession
from GuideBot.task.guide.qwen import QwenTourSession


class QwenTourIdleTests(unittest.TestCase):
    def test_ignored_create_rejection_falls_through_to_existing_timeout(self):
        async def run():
            session = self.session()
            session.__class__ = QwenTourSession
            session.secret = 'fixture'
            session.loop = asyncio.get_running_loop()
            session.question_timeout_s = .05
            session._question_cancelled = Mock(return_value=False)
            session._make_wait_prompt = Mock(return_value=None)
            session._play_resume_fallback = AsyncMock()
            session._interrupt = Mock()
            session.user_turns = {}
            session.current_turn = 0
            events = iter([
                dict(type='input_audio_buffer.committed', item_id='first'),
                dict(type='error', error=dict(code='invalid_value', param='response.create',
                     message='Cannot create response while user is speaking.')),
            ])

            async def recv():
                event = next(events, None)
                if event is None:
                    await asyncio.Future()
                return json.dumps(event)

            result = await M260CSession._turns(session, SimpleNamespace(recv=recv), 'listen')
            self.assertEqual(result, 'wake')
            self.assertEqual([call.args for call in session._set_audio_mode.call_args_list], [('off',), ('off',)])
            session._finish_question.assert_awaited_once()
            session._play_resume_fallback.assert_awaited_once_with('')

        asyncio.run(run())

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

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
from GuideBot.conversation.providers.qwen.protocol import QwenDialogue


class QwenTourIdleTests(unittest.TestCase):
    def test_unclear_ambient_transcript_prompts_once(self):
        async def run():
            session = self.session()
            session.loop = asyncio.get_running_loop()
            session.repeat_unanswered_question = True
            session.recover_ambient_question = True
            session.question_timeout_s = .04
            session._question_cancelled = Mock(return_value=False)
            session._interrupt = Mock()
            events = asyncio.Queue()
            ws = SimpleNamespace(recv=events.get)
            ambient = json.dumps(dict(type='conversation.item.ambient_audio_transcription.completed',
                                      transcript='你'))
            events.put_nowait(ambient)
            self.assertEqual(await session._turns(ws, 'listen'), 'repeat_question')
            session.report.assert_any_call('qwen.question_repeat', '请游客再说一次。',
                                           reason='ambient_question_unclear')
            events.put_nowait(ambient)
            self.assertEqual(await session._turns(ws, 'listen'), 'wake')
        asyncio.run(run())

    def test_question_timeout_without_speech_prompts_once(self):
        async def run():
            s = self.session()
            s.loop = asyncio.get_running_loop()
            s.repeat_unanswered_question = True
            s.question_timeout_s = .03
            s._question_cancelled = Mock(return_value=False)
            s._interrupt = Mock()
            ws = SimpleNamespace(recv=asyncio.Queue().get)
            self.assertEqual(await s._turns(ws, 'listen'), 'repeat_question')
            s.report.assert_any_call('qwen.question_repeat', '请游客再说一次。', reason='no_question_heard')
            self.assertEqual(await s._turns(ws, 'listen'), 'wake')
            s._finish_question.assert_awaited_once()
        asyncio.run(run())

    def test_ambient_question_submits_once_and_filters_late_audio_turn(self):
        async def run():
            raw = asyncio.Queue()
            wire = SimpleNamespace(recv=raw.get, send=AsyncMock())
            ws = QwenDialogue(wire, turn_mode='smart_turn_v2')
            question = '三平台指的是哪三平台？'
            for event in (
                dict(type='conversation.item.ambient_audio_transcription.completed',
                     transcript=question),
                dict(type='response.created', response={'id': 'text-reply'}),
                dict(type='input_audio_buffer.committed', item_id='late-audio'),
                dict(type='response.created', response={'id': 'late-reply'}),
                dict(type='response.audio.delta', response_id='late-reply', delta='AAA='),
                dict(type='response.audio.delta', response_id='text-reply', delta='AQI='),
                dict(type='response.done', response={'id': 'text-reply', 'status': 'completed'}),
            ):
                raw.put_nowait(json.dumps(event))
            event = json.loads(await ws.recv())
            await ws.send(json.dumps(dict(type='qwen.ambient_question.submit',
                                          item_id='ambient', text=event['transcript'])))
            await ws.send(json.dumps(dict(type='qwen.ambient_question.submit',
                                          item_id='ambient', text=question)))
            self.assertEqual(json.loads(await ws.recv())['type'], 'qwen.ambient_question.started')
            self.assertEqual(json.loads(await ws.recv())['response_id'], 'text-reply')
            self.assertEqual(json.loads(await ws.recv())['delta'], 'AQI=')
            self.assertEqual(json.loads(await ws.recv())['type'], 'response.output_audio.done')
            sent = [json.loads(call.args[0]) for call in wire.send.await_args_list]
            self.assertEqual([event['type'] for event in sent],
                             ['conversation.item.create', 'response.create'])
            self.assertEqual(sent[0]['item']['content'][0]['text'], question)
        asyncio.run(run())

    def test_formal_commit_wins_before_ambient_submission(self):
        async def run():
            raw = asyncio.Queue()
            wire = SimpleNamespace(recv=raw.get, send=AsyncMock())
            ws = QwenDialogue(wire, turn_mode='smart_turn_v2')
            for event in (
                dict(type='input_audio_buffer.committed', item_id='formal'),
                dict(type='response.created', response={'id': 'formal-reply'}),
            ):
                raw.put_nowait(json.dumps(event))
            self.assertEqual(json.loads(await ws.recv())['item_id'], 'formal')
            await ws.send(json.dumps(dict(type='qwen.ambient_question.submit',
                                          item_id='ambient', text='三平台指的是哪三平台？')))
            self.assertEqual(json.loads(await ws.recv())['response_id'], 'formal-reply')
            wire.send.assert_not_awaited()
        asyncio.run(run())

    def test_local_prompts_use_their_recorded_sample_rates(self):
        async def run():
            s = self.session()
            s.loop = asyncio.get_running_loop()
            s.speaker.pending_response_ids.return_value = set()
            s.speaker.is_playing.return_value = False
            await s._play_local_prompt('guide_retry')
            s.speaker.feed.assert_called_once()
            s.speaker.feed_pcm16.assert_not_called()
            await s._play_local_prompt('consultant_retry')
            s.speaker.feed_pcm16.assert_called_once()
        asyncio.run(run())

    def test_heard_invalid_turn_requests_one_repeat_then_finishes(self):
        async def run():
            s = self.session()
            s.loop = asyncio.get_running_loop()
            s.repeat_unanswered_question = True
            s.question_timeout_s = .08
            s._question_cancelled = Mock(return_value=False)
            s._interrupt = Mock()
            s.on_event = Mock()
            s.user_turns = {}
            s.final_asr_is_endpoint = False
            events = asyncio.Queue()
            ws = SimpleNamespace(recv=events.get)
            invalid = dict(type='input_audio_buffer.speech_stopped', reason='turn_invalid')

            events.put_nowait(json.dumps(invalid))
            self.assertEqual(await s._turns(ws, 'listen'), 'repeat_question')
            s._finish_question.assert_not_awaited()
            s.report.assert_any_call('qwen.question_repeat', '请游客再说一次。', reason='turn_invalid')

            events.put_nowait(json.dumps(invalid))
            self.assertEqual(await s._turns(ws, 'listen'), 'wake')
            s._finish_question.assert_awaited_once()

        asyncio.run(run())

    def test_prepared_question_audio_survives_context_refresh_and_reconnect(self):
        async def run(reuse):
            s = self.session()
            s._discard_microphone = s.input_queue.queue.clear
            connections = []
            s._reuse_question_dialog = AsyncMock(return_value=reuse)

            @asynccontextmanager
            async def connection():
                ws = object()
                connections.append(ws)
                yield ws

            async def turns(ws, state):
                if state == 'wake':
                    s.input_queue.put_nowait(b'first question frame')
                    s.question_capture_pending = True
                    return 'listen'
                self.assertEqual(s.input_queue.get_nowait(), b'first question frame')
                s.stopping.set()
                return 'wake'

            s._connected_dialog = connection
            s._turns = turns
            await s._dialogue()
            self.assertEqual(len(connections), 1 if reuse else 2)
            s._reuse_question_dialog.assert_awaited_once_with(connections[0])

        for reuse in (True, False):
            with self.subTest(reuse=reuse):
                asyncio.run(run(reuse))

    def test_quiescent_dialog_acknowledges_new_question_context(self):
        async def run():
            socket = SimpleNamespace(send=AsyncMock(), recv=AsyncMock(return_value=json.dumps({
                'type': 'session.updated', 'session': {'instructions': 'current interruption'},
            })))
            dialog = QwenDialogue(socket)
            dialog.instructions = 'previous interruption'
            self.assertTrue(await dialog.update_question_context('current interruption'))
            self.assertEqual(json.loads(socket.send.await_args.args[0])['session'],
                             {'instructions': 'current interruption'})
            dialog.response_active = True
            self.assertFalse(await dialog.update_question_context('another interruption'))
            socket.send.assert_awaited_once()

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

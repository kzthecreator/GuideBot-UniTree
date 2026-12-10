"""Exercise Task 1 readiness and phase deadlines without hardware."""
import asyncio
import json
import queue
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from GuideBot.conversation.m260c import ReopenAudioDialogue
from GuideBot.conversation.providers.qwen.session import QwenM260CSession


class ConsultantColdStartTests(unittest.IsolatedAsyncioTestCase):
    def test_full_microphone_queue_keeps_recent_frames_without_failing(self):
        session, _ = self.session()
        session.input_queue = queue.Queue(maxsize=2)
        session.microphone_suspended = threading.Event()
        session.audio_mode = 'listen'
        session._audio_trace = Mock()

        for frame in (b'aa', b'bb', b'cc'):
            session._queue_microphone(frame)

        self.assertEqual([session.input_queue.get_nowait() for _ in range(2)], [b'bb', b'cc'])
        self.assertEqual(session.stats['microphone_queue_dropped_frames'], 1)
        session._audio_trace.assert_called_once_with(
            'capture.uplink_queue_drop', dropped_frames=1, capture_seq=None, samples=1, mode='listen')

    async def test_ready_follows_unmute_and_keeps_immediate_frame(self):
        session, incoming = self.session()
        session.listen_ready = threading.Event()
        session.microphone_suspended = threading.Event()
        session.microphone_suspended.set()
        session._initial_dialog_state = lambda: 'listen'
        session._ready_message = lambda: 'ready'
        sent = []

        def announce(stage, message, **details):
            if stage == 'ready':
                self.assertEqual(sent, ['input_audio_unmute.commit'])
                self.assertFalse(session.microphone_suspended.is_set())
                session.input_queue.put_nowait(bytes(640))

        async def send(message):
            sent.append(json.loads(message)['type'])
            if sent[-1] == 'input_audio_buffer.append':
                session.stopping.set()

        session.report = announce
        await asyncio.wait_for(session._turns(SimpleNamespace(send=send, recv=incoming.get), 'listen'), 1)
        self.assertTrue(session.listen_ready.is_set())
        self.assertEqual(sent[-1], 'input_audio_buffer.append')

    async def test_first_response_can_start_at_18s_but_second_times_out(self):
        for previous_turns in (0, 1):
            session, incoming = self.session(previous_turns)
            ws = SimpleNamespace(send=self.ignore, recv=incoming.get)
            task = asyncio.create_task(session._turns(ws, 'listen'))
            incoming.put_nowait(json.dumps(dict(type='input_audio_buffer.committed', item_id='question')))
            await self.wait_for_turn(session, previous_turns + 1)
            session.loop.time.return_value = 18
            if previous_turns:
                with self.assertRaisesRegex(ReopenAudioDialogue, 'response_start'):
                    await asyncio.wait_for(task, 1)
            else:
                await asyncio.sleep(.04)
                self.assertFalse(task.done())
                incoming.put_nowait(json.dumps(dict(type='response.created', response_id='answer')))
                await asyncio.sleep(.04)
                session.loop.time.return_value = 44
                with self.assertRaisesRegex(ReopenAudioDialogue, 'response_content'):
                    await asyncio.wait_for(task, 1)

    async def test_reply_timeout_records_transport_snapshot(self):
        session, incoming = self.session()
        ws = SimpleNamespace(send=self.ignore, recv=incoming.get, timeout_diagnostics=lambda: {
            'connection_id': 'old', 'websocket_state': 'OPEN', 'websocket_last_pong_rtt_ms': 42.0,
        })
        task = asyncio.create_task(session._turns(ws, 'listen'))
        incoming.put_nowait(json.dumps(dict(type='input_audio_buffer.committed', item_id='question')))
        await self.wait_for_turn(session, 1)
        session.loop.time.return_value = 26
        with self.assertRaises(ReopenAudioDialogue) as caught:
            await asyncio.wait_for(task, 1)
        args, details = session.report.call_args
        self.assertEqual(args[0], 'doubao.turn_timeout')
        self.assertEqual(details['timeout_id'], caught.exception.timeout_id)
        self.assertEqual(details['phase'], 'response_start')
        self.assertEqual(details['connection_id'], 'old')
        self.assertEqual(details['websocket_last_pong_rtt_ms'], 42.0)

    async def test_search_has_separate_deadline_and_old_receiver_is_cancelled(self):
        session, incoming = self.session()
        ws = SimpleNamespace(send=self.ignore, recv=incoming.get)
        task = asyncio.create_task(session._turns(ws, 'listen'))
        incoming.put_nowait(json.dumps(dict(type='input_audio_buffer.committed', item_id='question')))
        await self.wait_for_turn(session, 1)
        incoming.put_nowait(json.dumps(dict(type='response.created')))
        incoming.put_nowait(json.dumps(dict(type='response.function_call_arguments.done', pending_search=True)))
        await asyncio.sleep(.06)
        session.loop.time.return_value = 30
        await asyncio.sleep(.04)
        self.assertFalse(task.done())
        session.loop.time.return_value = 61
        with self.assertRaisesRegex(ReopenAudioDialogue, 'search'):
            await asyncio.wait_for(task, 1)
        incoming.put_nowait('late response from the closed transport')
        self.assertEqual(incoming.qsize(), 1)

    async def wait_for_turn(self, session, turn):
        for _ in range(30):
            if session.current_turn == turn:
                return
            await asyncio.sleep(.01)
        self.fail('cloud commit was not processed')

    @staticmethod
    async def ignore(message):
        pass

    @staticmethod
    def session(previous_turns=0):
        session = QwenM260CSession.__new__(QwenM260CSession)
        session.provider_options = dict(consultant_timeouts=dict(
            commit_s=5, first_response_s=25, later_response_s=12, content_s=25, search_s=60))
        session.loop = SimpleNamespace(time=Mock(return_value=0))
        session.stopping = threading.Event()
        session.input_queue = queue.Queue()
        session.wake = Mock()
        session.speaker = Mock()
        session.report = Mock()
        session.on_event = Mock()
        session.audio_diagnostic = None
        session.stats = {'uploaded_bytes': 0}
        session.current_turn = previous_turns
        session.user_turns = {}
        return session, asyncio.Queue()

"""Ordinary conversation wakes once and cannot be interrupted mid-reply."""
import asyncio
import queue
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

from GuideBot.conversation.providers.doubao.session import DoubaoSession
from runtime.app.launcher import conversation_command
from runtime.app.workers.voice import VoiceWorker


class TerminalInterruptTests(unittest.TestCase):
    def session(self):
        s = DoubaoSession.__new__(DoubaoSession)
        s.ready = threading.Event(); s.ready.set()
        s.stopping = threading.Event()
        s.terminal_wake = threading.Event()
        s.microphone_suspended = threading.Event()
        s.input_queue = queue.Queue()
        s.loop = asyncio.get_running_loop()
        s.report = Mock(); s.wake = Mock(); s.speaker = Mock()
        s.wake.detect.return_value = True
        s.discarded = set(); s.on_event = Mock()
        return s

    def test_terminal_stops_and_wake_is_not_an_interrupt_command(self):
        for line in ['', ' ', 'stop']:
            self.assertEqual(conversation_command(line), 'stop')
        for line in ['wake', 'unknown']:
            with self.assertRaises(ValueError):
                conversation_command(line)

    def test_initial_wake_is_independent_of_disabled_playback_interrupt(self):
        s = DoubaoSession.__new__(DoubaoSession)
        self.assertFalse(s.voice_interrupt_enabled)
        self.assertEqual(s._initial_dialog_state(), 'wake')

    def test_normal_reply_ignores_keyword_and_rejects_terminal_interrupt(self):
        async def exercise():
            s = self.session()
            async def receive():
                await asyncio.Future()
            ws = SimpleNamespace(send=AsyncMock(), recv=receive)
            task = asyncio.create_task(s._turns(ws, 'reply'))
            try:
                await asyncio.sleep(0)
                s.input_queue.put_nowait(b'keyword')
                await asyncio.sleep(.03)
                self.assertFalse(task.done())
                s.wake.detect.assert_not_called()
                with self.assertRaises(ValueError):
                    s.request_wake()
                s.speaker.cancel.assert_not_called()
                ws.send.assert_not_awaited()
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        asyncio.run(exercise())

    def test_initial_wake_greets_and_then_listens_without_enabling_interrupts(self):
        async def exercise():
            s = self.session()
            s.gesture_enabled = False
            s.provider_options = {'greeting': True}
            s.speaker.pending_response_ids.return_value = set()
            s.speaker.is_playing.return_value = False
            events = asyncio.Queue()
            sent = []
            async def send(message):
                event = __import__('json').loads(message)
                sent.append(event['type'])
                if event['type'] == 'speech_text_buffer.commit':
                    for kind in ['response.output_audio.delta', 'response.output_audio.done']:
                        events.put_nowait(__import__('json').dumps(dict(type=kind, delta='AAA=')))
            async def listen(ws):
                s.stopping.set()
            s._listen = AsyncMock(side_effect=listen)
            task = asyncio.create_task(s._turns(SimpleNamespace(send=send, recv=events.get), 'wake'))
            await asyncio.sleep(0)
            s.input_queue.put_nowait(b'wake')
            await asyncio.wait_for(task, 1)
            self.assertEqual(sent, ['speech_text_buffer.commit'])
            s._listen.assert_awaited_once()
            self.assertFalse(s.voice_interrupt_enabled)
        asyncio.run(exercise())

    def test_resource_rpc_cannot_bypass_no_interrupt_policy(self):
        w = VoiceWorker.__new__(VoiceWorker)
        w.session_id = 's'; w.generation = 1; w.state = 'active'
        w.options = dict(service='conversation', voice_provider='doubao')
        w.session = Mock()
        with self.assertRaises(ValueError):
            w.rpc(dict(op='conversation_interrupt', session_id='s', generation=1))
        w.session.request_wake.assert_not_called()

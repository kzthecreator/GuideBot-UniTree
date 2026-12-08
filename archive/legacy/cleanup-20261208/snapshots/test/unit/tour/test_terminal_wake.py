"""Terminal wake follows the keyword wake transport path, without audio/network."""
import asyncio
import json
import queue
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from runtime.app.launcher import tour_command, choose_start_point
from GuideBot.task.guide.doubao import DoubaoTourSession
from GuideBot.task.guide.session import TourSession


class TerminalWakeTests(unittest.TestCase):
    def session(self):
        s = DoubaoTourSession.__new__(DoubaoTourSession)
        s.ready = threading.Event(); s.ready.set()
        s.stopping = threading.Event()
        s.terminal_wake = threading.Event()
        s.microphone_suspended = threading.Event()
        s.input_queue = queue.Queue()
        s.loop = asyncio.get_running_loop()
        s.report = Mock()
        s.wake = Mock(); s.wake.detect.return_value = False
        s.speaker = Mock()
        s.gesture_enabled = True; s.gestures = Mock()
        s.discarded = set()
        s.on_event = Mock()
        s._question_cancelled = Mock(return_value=False)
        s._begin_question = AsyncMock()
        s._listen = AsyncMock()
        return s

    def test_false_keyword_cannot_interrupt_but_enter_still_can(self):
        async def exercise(state):
            s = self.session()
            self.assertTrue(s.voice_interrupt_enabled)
            s.wake.detect.return_value = False
            async def receive():
                await asyncio.Future()
            task = asyncio.create_task(s._turns(SimpleNamespace(send=AsyncMock(), recv=receive), state))
            try:
                await asyncio.sleep(0)
                s.input_queue.put_nowait(b'false-positive')
                await asyncio.sleep(.03)
                self.assertFalse(task.done())
                self.assertGreaterEqual(s.wake.detect.call_count, 1)
                s._begin_question.assert_not_awaited()
                s.request_wake()
                self.assertEqual(await asyncio.wait_for(task, 1), 'listen')
                s._begin_question.assert_awaited_once_with(source='terminal_enter')
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        for state in ('wake', 'reply'):
            asyncio.run(exercise(state))

    def test_blank_enter_maps_to_wake_without_changing_start_point_enter(self):
        self.assertEqual(tour_command(''), {'command': 'wake'})
        self.assertEqual(tour_command('   '), {'command': 'wake'})
        self.assertEqual(tour_command('wake'), {'command': 'wake'})
        with patch('builtins.input', return_value=''):
            self.assertEqual(choose_start_point([{'name': 'opening'}]), 0)

    def test_tour_control_routes_wake_to_transport_request(self):
        s = TourSession.__new__(TourSession)
        s.request_wake = Mock()
        s.tour = Mock(); s.tour.snapshot.return_value = {'phase': 'NARRATING'}
        reply = queue.Queue()
        s._handle_control(dict(command='wake', fields={}, reply=reply))
        s.request_wake.assert_called_once()
        self.assertEqual(reply.get_nowait(), (True, {'phase': 'NARRATING'}))

    def test_enter_bypasses_keyword_detection_and_opens_question(self):
        async def exercise():
            s = self.session()
            async def receive():
                await asyncio.Future()
            ws = SimpleNamespace(send=AsyncMock(), recv=receive)
            s.request_wake()
            self.assertEqual(await asyncio.wait_for(s._turns(ws, 'wake'), 1), 'listen')
            s.wake.detect.assert_not_called()
            s._begin_question.assert_awaited_once_with(source='terminal_enter')
            self.assertTrue(s.microphone_suspended.is_set())
            self.assertFalse(s.terminal_wake.is_set())
        asyncio.run(exercise())

    def test_enter_cancels_playing_answer_audio_and_gestures(self):
        async def exercise():
            s = self.session(); events = asyncio.Queue()
            events.put_nowait(json.dumps(dict(type='response.output_audio.delta', delta='AAA=')))
            def observe(event):
                if event['type'] == 'response.audio.delta':
                    s.request_wake()
            s.on_event.side_effect = observe
            ws = SimpleNamespace(send=AsyncMock(), recv=events.get)
            self.assertEqual(await asyncio.wait_for(s._turns(ws, 'listen'), 1), 'listen')
            rid = s.speaker.cancel.call_args.args[0]
            s.speaker.cancel.assert_called_once_with(rid, 'terminal_enter')
            s.gestures.submit.assert_called_once_with('cancel', rid, reason='tour_answer_interrupted')
            types = [json.loads(c.args[0])['type'] for c in ws.send.call_args_list]
            self.assertIn('response.cancel', types)
            s._begin_question.assert_awaited_once_with(source='terminal_enter')
        asyncio.run(exercise())

    def test_waiting_for_cloud_answer_disables_voice_processing_but_enter_cancels(self):
        async def exercise():
            s = self.session()
            s.current_turn = 0; s.response_turns = {}; s.user_turns = {}
            events = asyncio.Queue()
            events.put_nowait(json.dumps(dict(type='conversation.item.input_audio_transcription.completed', text='问题')))
            ws = SimpleNamespace(send=AsyncMock(), recv=events.get)
            task = asyncio.create_task(s._turns(ws, 'listen'))
            try:
                await asyncio.sleep(.03)
                self.assertEqual(s.audio_mode, 'off')
                s.input_queue.put_nowait(b'not-another-wake')
                await asyncio.sleep(.03)
                s.wake.detect.assert_not_called()
                s.request_wake()
                self.assertEqual(await asyncio.wait_for(task, 1), 'listen')
                types = [json.loads(c.args[0])['type'] for c in ws.send.call_args_list]
                self.assertIn('response.cancel', types)
            finally:
                task.cancel(); await asyncio.gather(task, return_exceptions=True)
        asyncio.run(exercise())

    def test_enter_while_listening_does_not_restart_question(self):
        async def exercise():
            s = self.session()
            def report(kind, *args, **kwargs):
                if kind == 'doubao.already_listening':
                    s.stopping.set()
            s.report.side_effect = report
            async def receive():
                await asyncio.Future()
            ws = SimpleNamespace(send=AsyncMock(), recv=receive)
            s.request_wake()
            await asyncio.wait_for(s._turns(ws, 'listen'), 1)
            s._begin_question.assert_not_awaited()
            self.assertFalse(s.terminal_wake.is_set())
        asyncio.run(exercise())

    def test_request_before_ready_is_rejected(self):
        async def exercise():
            s = self.session(); s.ready.clear()
            with self.assertRaisesRegex(ValueError, '尚未就绪'):
                s.request_wake()
            self.assertFalse(s.terminal_wake.is_set())
        asyncio.run(exercise())

    def test_keyword_and_terminal_share_the_tour_question_entry(self):
        async def exercise():
            for source in ['wake_word', 'terminal_enter']:
                s = self.session(); ws = SimpleNamespace(send=AsyncMock())
                await s._wake_tour(ws, 'wake', None, source)
                s._begin_question.assert_awaited_once_with(source=source)
                ws.send.assert_not_awaited()
        asyncio.run(exercise())

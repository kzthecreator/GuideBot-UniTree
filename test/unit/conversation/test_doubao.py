import asyncio
import json
import queue
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from GuideBot.conversation.providers.doubao.session import DoubaoSession, GREETING


class DoubaoTurnTests(unittest.TestCase):
    def test_service_error_preserves_reason_and_redacts_credentials(self):
        session = DoubaoSession.__new__(DoubaoSession)
        session.secret = 'test-api-secret'
        session.provider_options = {'headers': {'X-Api-Access-Key': 'test-access-secret'}}
        event = {'type': 'error', 'error': {'code': 45000292, 'message':
                 'quota exceeded for types: concurrency\n test-api-secret test-access-secret'}}
        with self.assertRaises(RuntimeError) as caught:
            session._decode(json.dumps(event))
        message = str(caught.exception)
        self.assertIn('45000292: quota exceeded for types: concurrency', message)
        self.assertNotIn('test-api-secret', message)
        self.assertNotIn('test-access-secret', message)
        self.assertNotIn('\n', message)

    def test_service_error_without_message_keeps_code(self):
        session = DoubaoSession.__new__(DoubaoSession)
        with self.assertRaisesRegex(RuntimeError, 'SeedDuplex 服务错误 45000292$'):
            session._decode(json.dumps({'type': 'error', 'status_code': 45000292}))

    def test_wake_during_reply_mutes_upload_and_cancels_old_response(self):
        asyncio.run(self.exercise())

    async def exercise(self):
        session = DoubaoSession.__new__(DoubaoSession)
        session.voice_interrupt_enabled = True
        session.idle_after_reply = True
        session.microphone_suspended = threading.Event()
        session.gesture_enabled = True
        session.gestures = Mock()
        session.provider_options = {'greeting': True}
        session.loop = asyncio.get_running_loop()
        session.stopping = threading.Event()
        session.input_queue = queue.Queue()
        session.wake = Mock()
        session.wake.detect.return_value = True
        session.speaker = Mock()
        session.report = Mock()
        session.on_event = Mock()
        session.discarded = set()
        events = asyncio.Queue()
        sent = []

        async def send(message):
            event = json.loads(message)
            sent.append(event['type'])
            if event['type'] == 'input_audio_unmute.commit':
                events.put_nowait(json.dumps(dict(type='response.output_audio.delta', delta='AAA=')))

        def on_event(event):
            if event['type'] == 'response.audio.delta':
                session.input_queue.put_nowait(b'wake')

        session.on_event.side_effect = on_event
        ws = SimpleNamespace(send=send, recv=events.get)
        session._begin_question = Mock(side_effect=self.noop)
        session._question_cancelled = Mock(return_value=False)
        task = asyncio.create_task(session._turns(ws, 'listen'))
        await asyncio.sleep(0)
        self.assertEqual(await asyncio.wait_for(task, 1), 'listen')
        self.assertEqual(sent, ['input_audio_unmute.commit', 'input_audio_mute.commit', 'response.cancel'])
        session.speaker.cancel.assert_called_once()
        rows = [call.args[0] for call in session.on_event.call_args_list]
        self.assertEqual(rows[0]['response']['id'], rows[-1]['response']['id'])
        self.assertEqual(rows[-1]['response']['status'], 'cancelled')
        session._begin_question.assert_called_once_with(source='wake_word')

    async def noop(self, *args, **kwargs):
        pass

    def test_tour_resumes_after_playback_drains(self):
        asyncio.run(self.exercise_resume())

    def test_tour_initial_silence_resumes_directly(self):
        asyncio.run(self.exercise_resume(initial_silence=True))

    async def exercise_resume(self, initial_silence=False):
        from unittest.mock import AsyncMock

        session = DoubaoSession.__new__(DoubaoSession)
        session.loop = asyncio.get_running_loop()
        session.stopping = threading.Event()
        session.input_queue = queue.Queue()
        session.wake = Mock()
        session.speaker = Mock()
        session.speaker.pending_response_ids.return_value = set()
        session.speaker.is_playing.return_value = False
        session.report = Mock()
        session.on_event = Mock()
        session._finish_question = AsyncMock()
        session.idle_after_reply = True
        session.question_timeout_s = .02 if initial_silence else .2
        events = asyncio.Queue()
        sent = []
        completed = []

        async def send(message):
            event = json.loads(message)
            sent.append(event)
            if event['type'] == 'input_audio_unmute.commit' and not initial_silence:
                events.put_nowait(json.dumps(dict(type='response.output_audio.delta', delta='AAA=')))
                events.put_nowait(json.dumps(dict(type='response.output_audio.done')))
        def observe(event):
            if event['type'] == 'response.done':
                completed.append(session.loop.time())
                session.speaker.is_playing.return_value = True
                session.loop.call_later(.025, setattr, session.speaker.is_playing, 'return_value', False)

        session.on_event.side_effect = observe
        task = asyncio.create_task(session._turns(SimpleNamespace(send=send, recv=events.get), 'listen'))

        if not initial_silence:
            async def stop_after_resume():
                self.assertFalse(session.speaker.is_playing())
                session.stopping.set()
            session._finish_question.side_effect = stop_after_resume
        await asyncio.wait_for(task, 3 if not initial_silence else 1)
        self.assertEqual([item['type'] for item in sent], [
            'input_audio_unmute.commit',
        ] + ([] if initial_silence else ['input_audio_mute.commit']))
        self.assertEqual(len(completed), 0 if initial_silence else 1)
        session._finish_question.assert_awaited_once()

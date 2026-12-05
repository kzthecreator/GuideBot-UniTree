import asyncio
import json
import queue
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from GuideBot.conversation.doubao import DoubaoSession, GREETING


class DoubaoTurnTests(unittest.TestCase):
    def test_service_error_preserves_reason_and_redacts_credentials(self):
        session = DoubaoSession.__new__(DoubaoSession)
        session.secret = 'test-api-secret'
        session.doubao = {'headers': {'X-Api-Access-Key': 'test-access-secret'}}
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
        session.gesture_enabled = True
        session.gestures = Mock()
        session.doubao = {'greeting': True}
        session.loop = asyncio.get_running_loop()
        session.stopping = threading.Event()
        session.input_queue = queue.Queue()
        session.wake = Mock()
        session.wake.detect.side_effect = [True, True]
        session.speaker = Mock()
        session.report = Mock()
        session.on_event = Mock()
        session.discarded = set()
        events = asyncio.Queue()
        sent = []

        async def send(message):
            event = json.loads(message)
            sent.append(event['type'])
            if event['type'] == 'speech_text_buffer.commit':
                events.put_nowait(json.dumps(dict(type='response.output_audio.delta', delta='AAA=')))

        def on_event(event):
            if event['type'] == 'response.audio.delta':
                session.input_queue.put_nowait(b'wake')

        session.on_event.side_effect = on_event
        ws = SimpleNamespace(send=send, recv=events.get)
        task = asyncio.create_task(session._turns(ws, 'wake'))
        await asyncio.sleep(0)
        session.input_queue.put_nowait(b'wake')
        self.assertEqual(await asyncio.wait_for(task, 1), 'listen')
        self.assertEqual(sent, ['speech_text_buffer.commit', 'response.cancel'])
        created, audio, cancelled = [call.args[0] for call in session.on_event.call_args_list]
        rid = created['response']['id']
        prepared = session.gestures.submit.call_args
        self.assertEqual(prepared.args, ('prepared', rid))
        from GuideBot.gesture.catalog import Catalog
        from GuideBot.tour.gestures import validate_segment
        payload = json.loads(prepared.kwargs['text'])
        units, plans = validate_segment(payload, Catalog())
        self.assertEqual(payload['text'], GREETING)
        self.assertEqual(plans[0].action, 'B_Open_Hold')
        cue = payload['plans'][0]['keyframes'][0]['unit']
        self.assertEqual(units[cue]['text'], '请')
        self.assertEqual(audio['response_id'], rid)
        self.assertEqual(cancelled['response']['id'], rid)
        session.speaker.cancel.assert_called_once()
        last_event = session.on_event.call_args.args[0]
        self.assertEqual(last_event['response']['status'], 'cancelled')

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

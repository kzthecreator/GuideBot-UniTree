import asyncio
import io
import json
import struct
import unittest
from unittest.mock import patch
import wave

from websockets.protocol import State

from GuideBot.conversation.providers.qwen.protocol import QwenDialogue
from GuideBot.conversation.providers.qwen.session import QwenM260CSession
from GuideBot.conversation.providers.qwen.voiceprint import (
    ASR, ConversationHistory, EnrollmentConfig, QwenDialogueRouter,
    VoiceprintEnrollment, VoiceprintEnrollmentCollector, wav_bytes,
)


def event(kind, **fields):
    return dict(type=kind, **fields)


class Socket:
    state = State.OPEN

    def __init__(self, *events):
        self.events = asyncio.Queue()
        for item in events:
            self.events.put_nowait(item)
        self.sent = []
        self.readers = 0

    async def recv(self):
        self.readers += 1
        try:
            if self.readers != 1:
                raise AssertionError('concurrent readers')
            item = await self.events.get()
            if isinstance(item, Exception):
                raise item
            return json.dumps(item)
        finally:
            self.readers -= 1

    async def send(self, message):
        item = json.loads(message)
        self.sent.append(item)
        if item['type'] == 'conversation.item.create':
            self.events.put_nowait(event('conversation.item.created', item=item['item']))

    async def close(self):
        self.state = State.CLOSED


CREATED = event('session.created')
UPDATED = event('session.updated', session={'turn_detection': {'type': 'smart_turn_v2'}})
PROGRESS = event('voiceprint_audio_list.in_progress', item_id='vp')
COMPLETE = event('voiceprint_audio_list.completed', item_id='vp')
PCM = struct.pack('<h', 1000) * 64000


class CollectorTests(unittest.TestCase):
    def test_event_order_dedup_and_quality(self):
        collector = VoiceprintEnrollmentCollector(EnrollmentConfig(), lambda _: None)
        for phase in range(1, 5):
            sample = PCM if phase in (1, 4) else (b'\0' * len(PCM) if phase == 2 else PCM[:200])
            transcript = '请问大厅在哪里' if phase != 4 else '下一站在哪里'
            collector.wire(sample, len(sample) // 2, phase)
            commit = event('input_audio_buffer.committed', item_id=str(phase))
            final = event(ASR, item_id=str(phase), transcript=transcript)
            for item in ([final, commit, final, commit] if phase % 2 else [commit, final]):
                collector.observe(item)
        self.assertEqual(collector.samples, [PCM, PCM])
        self.assertTrue(collector.ready())
        self.assertTrue(collector.exhausted)
        collector.wire(PCM, len(PCM)//2, 5)
        self.assertFalse(collector.pcm)

    def test_trims_long_silence_and_preserves_frame_order(self):
        collector = VoiceprintEnrollmentCollector(EnrollmentConfig(), lambda _: None)
        padding = b'\0' * 32000 * 30
        # Quiet samples inside active frames still belong to the speech window.
        speech = struct.pack('<hhhh', 1000, 0, 0, 0) * 6400
        for phase in (1, 2, 3):
            stream = padding + speech + padding
            for offset in range(0, len(stream), 1000):
                chunk = stream[offset:offset + 1000]
                collector.wire(chunk, len(chunk) // 2, phase)
                self.assertLessEqual(len(collector.pcm), collector.sample_limit)
            collector.observe(event('input_audio_buffer.committed', item_id=str(phase)))
            collector.observe(event(ASR, item_id=str(phase), transcript='请问大厅在哪里'))
        self.assertEqual(collector.samples, [speech] * 3)
        self.assertTrue(collector.ready())

    def test_rejects_overlong_speech_window(self):
        collector = VoiceprintEnrollmentCollector(EnrollmentConfig(), lambda _: None)
        for _ in range(3):
            collector.wire(PCM, len(PCM) // 2, 1)
        collector.observe(event('input_audio_buffer.committed', item_id='one'))
        collector.observe(event(ASR, item_id='one', transcript='请问大厅在哪里'))
        self.assertTrue(collector.overflow)
        self.assertFalse(collector.samples)

    def test_wav_preserves_pcm(self):
        with wave.open(io.BytesIO(wav_bytes(PCM)), 'rb') as stream:
            self.assertEqual((stream.getframerate(), stream.getnchannels(), stream.getsampwidth()),
                             (16000, 1, 2))
            self.assertEqual(stream.readframes(stream.getnframes()), PCM)

    def test_gates_do_not_construct_storage(self):
        session = object.__new__(QwenM260CSession)
        session.report = lambda *args, **kwargs: None
        session._initial_dialog_state = lambda: 'listen'
        session.force_submit = session.diagnose_audio = False
        session.qwen = {'turn_mode': 'smart_turn_v2'}
        with patch('GuideBot.conversation.providers.qwen.session.OSSVoiceprintStorage') as storage:
            self.assertIsNone(session._start_enrollment())
            session.qwen['voiceprint_enrollment'] = {'enabled': True, 'single_visitor': False}
            self.assertIsNone(session._start_enrollment())
            storage.assert_not_called()
            session.qwen['voiceprint_enrollment']['single_visitor'] = True
            self.assertIsInstance(session._start_enrollment(), VoiceprintEnrollment)
            storage.assert_called_once()
            storage.side_effect = ValueError
            self.assertIsNone(session._start_enrollment())


class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_first_update_waits_for_matching_completion(self):
        socket = Socket(CREATED, PROGRESS, UPDATED,
                        event(COMPLETE['type'], item_id='wrong'), COMPLETE)
        calls = []
        dialogue = QwenDialogue(socket)
        result = await dialogue.initialize('prompt', voiceprint_urls=['https://example.invalid/a'],
                                           registration_started=lambda: calls.append(True))
        self.assertEqual(result, UPDATED)
        self.assertEqual(calls, [True])
        self.assertEqual([e['type'] for e in socket.sent], ['session.update'])
        self.assertEqual(socket.sent[0]['session']['turn_detection']['voiceprint_audio_urls'],
                         ['https://example.invalid/a'])

    async def test_registration_failure_cases(self):
        for ending, error in (
            ([event('voiceprint_audio_list.failed', item_id='vp')], RuntimeError),
            ([event('error', error={'message': 'private signed URL'})], RuntimeError),
            ([OSError('socket lost')], OSError),
            ([event(COMPLETE['type'], item_id='wrong')], asyncio.TimeoutError),
        ):
            with self.subTest(error=error):
                dialogue = QwenDialogue(Socket(CREATED, PROGRESS, UPDATED, *ending))
                with self.assertRaises(error) as failure:
                    await asyncio.wait_for(dialogue.initialize('p', voiceprint_urls=['url']), .03)
                self.assertNotIn('private signed URL', str(failure.exception))

    async def test_history_waits_for_final_asr_and_injects_pairs_once(self):
        history = ConversationHistory(10)
        for idx in ('one', 'two'):
            history.observe(event('input_audio_buffer.committed', item_id=idx))
            history.observe(event('response.created', response={'id': idx}))
            history.observe(event('response.audio_transcript.done', transcript='回答' + idx))
            history.observe(event('response.done', response={'id': idx, 'status': 'completed'}))
            self.assertTrue(history.awaiting_transcript)
            history.observe(event(ASR, item_id=idx, transcript='问题' + idx))
        socket = Socket()
        injected = set()
        dialogue = QwenDialogue(socket)
        await history.sync(dialogue, injected)
        await history.sync(dialogue, injected)
        self.assertEqual([e['type'] for e in socket.sent], ['conversation.item.create'] * 4)
        self.assertEqual([e['item']['content'][0] for e in socket.sent], [
            {'type': 'input_text', 'text': '问题one'}, {'type': 'output_text', 'text': '回答one'},
            {'type': 'input_text', 'text': '问题two'}, {'type': 'output_text', 'text': '回答two'},
        ])

    async def test_enrollment_starts_with_two_qualifying_turns(self):
        from unittest.mock import AsyncMock, Mock

        enrollment = VoiceprintEnrollment(Mock(), EnrollmentConfig(), Mock())
        enrollment.prepare = AsyncMock()
        for phase in (1, 2):
            enrollment.wire(PCM, len(PCM) // 2, phase)
            enrollment.observe(event('input_audio_buffer.committed', item_id=str(phase)))
            if phase == 2:
                self.assertIsNone(enrollment.task)
            enrollment.observe(event(ASR, item_id=str(phase), transcript='请问大厅在哪里'))
        self.assertIsNotNone(enrollment.task)
        await enrollment.task
        enrollment.prepare.assert_awaited_once_with([PCM, PCM])

    async def test_failed_candidate_closes_and_deletes_uploads(self):
        for events in (
            (CREATED, PROGRESS, UPDATED, event('voiceprint_audio_list.failed', item_id='vp')),
            (CREATED, PROGRESS, UPDATED, COMPLETE, event('error')),
        ):
            with self.subTest(events=events):
                b = Socket(*events)
                keys = set()
                stages = []

                def upload(key, data, ttl):
                    keys.add(key)
                    return 'https://example.invalid/' + key

                async def open_dialogue(*, voiceprint=False):
                    return QwenDialogue(b)

                class Session:
                    voice = 'voice'

                    def report(self, stage, *args, **kwargs):
                        stages.append(stage)

                    def _dialog_instructions(self):
                        return 'prompt'

                    _open_qwen_dialogue = staticmethod(open_dialogue)

                from types import SimpleNamespace
                storage = SimpleNamespace(upload=upload, delete=keys.remove)
                enrollment = VoiceprintEnrollment(Session(), EnrollmentConfig(), storage)
                enrollment.history.pairs.append(('turn', '问题', '回答'))
                await enrollment.prepare([PCM])
                self.assertIsNone(enrollment.candidate)
                self.assertFalse(keys)
                self.assertEqual(b.state, State.CLOSED)
                self.assertIn('qwen.voiceprint.fallback', stages)

    async def test_switch_cancels_old_reader_and_routes_audio_only_to_candidate(self):
        a, b = Socket(), Socket(CREATED, PROGRESS, UPDATED)
        primary = QwenDialogue(a)

        class Storage:
            def __init__(self):
                self.keys = set()

            def upload(self, key, data, ttl):
                self.keys.add(key)
                return 'https://example.invalid/' + key

            def delete(self, key):
                self.keys.remove(key)

        class Session:
            voice = 'voice'
            stages = []

            def _dialog_instructions(self):
                return 'prompt'

            def report(self, stage, *args, **kwargs):
                self.stages.append(stage)

            async def _open_qwen_dialogue(self, *, voiceprint=False):
                return QwenDialogue(b)

        session, storage = Session(), Storage()
        enrollment = VoiceprintEnrollment(session, EnrollmentConfig(), storage)
        router = QwenDialogueRouter(primary)
        enrollment.task = asyncio.create_task(enrollment.prepare([PCM, PCM]))
        pending = asyncio.create_task(router.recv())
        await asyncio.sleep(0)
        self.assertFalse(await enrollment.switch(router, pending))
        await router.send(json.dumps(event('input_audio_unmute.commit')))
        await router.send(json.dumps(event('input_audio_buffer.append', audio='AAE=')))
        self.assertEqual(len(a.sent), 1)
        b.events.put_nowait(COMPLETE)
        await enrollment.task
        self.assertFalse(storage.keys)
        self.assertTrue(await enrollment.switch(router, pending))
        self.assertTrue(pending.cancelled())
        self.assertEqual(a.state, State.CLOSED)
        await router.send(json.dumps(event('input_audio_unmute.commit')))
        await router.send(json.dumps(event('input_audio_buffer.append', audio='AAE=')))
        self.assertEqual(len(a.sent), 1)
        self.assertEqual(b.sent[-1]['type'], 'input_audio_buffer.append')
        # A transcript without its own commit must remain visible even when
        # the next committed item refers to it as the previous item.
        enrollment.observe_active(event(ASR, item_id='uncommitted', transcript='测试'))
        self.assertIn('uncommitted', enrollment.pending_commits)
        enrollment._report_uncommitted('uncommitted')
        self.assertIn('qwen.voiceprint.commit_wait_timeout', session.stages)
        enrollment.observe_active(event('input_audio_buffer.committed',
                                        item_id='next', previous_item_id='uncommitted'))
        self.assertFalse(enrollment.pending_commits)
        self.assertIn('qwen.voiceprint.commit_observed', session.stages)
        b.events.put_nowait(event('response.created', response={'id': 'after-switch'}))
        b.events.put_nowait(event('response.done', response={'id': 'after-switch', 'status': 'completed'}))
        await router.recv()
        await router.recv()
        self.assertIn('qwen.voiceprint.active_response_completed', session.stages)
        await router.close()
        await enrollment.close_candidate()
        self.assertEqual(b.state, State.CLOSED)

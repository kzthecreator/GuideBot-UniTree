"""Offline protocol fixtures only; never use credentials or network."""
import asyncio,base64,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from GuideBot.conversation.providers.qwen.protocol import QwenDialogue,settings


class QwenTests(unittest.TestCase):
    def test_regional_credentials_use_separate_file_without_echoing_key(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'qwen.env';p.write_text("QWEN_API_KEY='private'\nQWEN_REGION=cn-beijing\nQWEN_WORKSPACE_ID=testspace\n")
            with patch.dict('os.environ',{'QWEN_CONFIG_FILE':str(p)},clear=True):cfg=settings()
            self.assertIn('testspace.cn-beijing.maas.aliyuncs.com',cfg['url'])
            self.assertNotIn('private',cfg['url'])
            p.write_text("QWEN_API_KEY=private\nQWEN_REGION=ap-southeast-1\n")
            with patch.dict('os.environ',{'QWEN_CONFIG_FILE':str(p)},clear=True):cfg=settings()
            self.assertIn('dashscope-intl.aliyuncs.com',cfg['url'])

    def test_gateway_error_without_event_type(self):
        async def run():
            payload = {
                'code': 'AllocationQuota.FreeTierOnly',
                'message': 'The free quota has been exhausted.',
                'request_id': 'quota-test',
            }

            async def recv():
                return json.dumps(payload)

            dialogue = QwenDialogue(SimpleNamespace(recv=recv))
            with self.assertRaisesRegex(RuntimeError, 'AllocationQuota.FreeTierOnly'):
                await dialogue.initialize('facts')
            self.assertEqual(json.loads(await dialogue.recv()),
                             {'type': 'error', 'error': payload})
        asyncio.run(run())

    def test_handshake_declares_16k_pcm_and_24k_pcm_native_search_auto_rate(self):
        async def run():
            q=asyncio.Queue();sent=[]
            for e in [dict(type='session.created'),dict(type='session.updated',session=dict(turn_detection={'type':'smart_turn_v2'},input_audio_format='pcm',output_audio_format='pcm',enable_search=True))]:q.put_nowait(json.dumps(e))
            async def send(e):sent.append(json.loads(e))
            d=QwenDialogue(SimpleNamespace(send=send,recv=q.get))
            await d.initialize('facts')
            cfg=sent[0]['session']
            self.assertEqual(cfg['input_audio_format'],'pcm');self.assertEqual(cfg['output_audio_format'],'pcm')
            self.assertEqual(cfg['speech_rate'],1.)
            self.assertEqual(cfg['turn_detection']['type'],'smart_turn_v2')
            self.assertEqual(cfg['search_options'],{'enable_source':True})
        asyncio.run(run())

    def test_auto_upload_is_bit_identical_16k_and_never_commits_or_clears(self):
        async def run():
            sent=[];wire=[]
            async def send(e):sent.append(json.loads(e))
            d=QwenDialogue(SimpleNamespace(send=send),wire=lambda pcm,*args:wire.append(pcm))
            await d.send(json.dumps(dict(type='input_audio_unmute.commit')))
            raw=bytes(range(256))*2
            await d.send(json.dumps(dict(type='input_audio_buffer.append',audio=base64.b64encode(raw).decode())))
            await d.send(json.dumps(dict(type='input_audio_mute.commit')))
            self.assertEqual([x['type'] for x in sent],['input_audio_buffer.append'])
            self.assertEqual(base64.b64decode(sent[0]['audio']),raw)
            self.assertEqual(wire,[raw])
            with self.assertRaises(RuntimeError):await d.send(json.dumps(dict(type='input_audio_buffer.commit')))
        asyncio.run(run())

    def test_manual_commit_creates_response_once_and_normalizes_audio(self):
        async def run():
            sent=[];q=asyncio.Queue()
            async def send(e):sent.append(json.loads(e))
            d=QwenDialogue(SimpleNamespace(send=send,recv=q.get),turn_mode=None)
            await d.send(json.dumps(dict(type='input_audio_unmute.commit')))
            await d.send(json.dumps(dict(type='input_audio_buffer.commit')))
            with self.assertRaises(RuntimeError):await d.send(json.dumps(dict(type='input_audio_buffer.commit')))
            self.assertEqual([e['type'] for e in sent],['input_audio_buffer.clear','input_audio_buffer.commit','response.create'])
            for e in [dict(type='response.created',response={'id':'r'}),dict(type='response.audio.delta',response_id='r',delta='AAA='),dict(type='response.audio_transcript.done',response_id='r',transcript='回答'),dict(type='response.done',response={'id':'r','status':'completed','search_info':{'search_results':[{'title':'来源'}]}})]:q.put_nowait(json.dumps(e))
            events=[json.loads(await d.recv()) for _ in range(4)]
            self.assertEqual([e['type'] for e in events],['response.created','response.output_audio.delta','response.output_text.done','response.output_audio.done'])
            self.assertEqual(events[1]['response_id'],'r')
            self.assertEqual(d.output_samples,1)
        asyncio.run(run())

    def test_handshake_and_response_use_real_runtime_trace_callback(self):
        from GuideBot.conversation.providers.doubao.session import DoubaoSession
        from unittest.mock import Mock
        async def run():
            session = DoubaoSession.__new__(DoubaoSession)
            import threading
            session.log_lock = threading.Lock()
            session._write_log = Mock()
            incoming = asyncio.Queue()
            for event in [dict(type='session.created'),
                          dict(type='session.updated', session=dict(turn_detection={'type':'smart_turn_v2'})),
                          dict(type='response.created', response={'id':'r'}),
                          dict(type='response.done', response={'id':'r', 'status':'completed'})]:
                incoming.put_nowait(json.dumps(event))
            async def send(message):pass
            dialogue = QwenDialogue(SimpleNamespace(send=send, recv=incoming.get),
                                    trace=session._audio_trace)
            await dialogue.initialize('facts')
            await dialogue.recv()
            await dialogue.recv()
            self.assertEqual(session._write_log.call_count, 5)
            self.assertEqual(session._write_log.call_args_list[0].args[0], 'qwen.cloud.session.created')
            self.assertEqual(session._write_log.call_args_list[0].kwargs['provider_event']['type'], 'session.created')
        asyncio.run(run())

    def test_errors_are_redacted(self):
        d=QwenDialogue(None,secret='private')
        self.assertNotIn('private',json.dumps(d.redact({'error':'private','api_key':'private'})))


class QwenTourFollowupTests(unittest.IsolatedAsyncioTestCase):
    async def test_cloud_rejects_followup_after_new_speech_starts(self):
        events = iter([
            dict(type='response.done', response=dict(output=[
                dict(type='function_call', name='tour_resume', call_id='context', arguments='{}')])),
            dict(type='input_audio_buffer.speech_started', item_id='next'),
            dict(type='error', error=dict(code='invalid_value', param='response.create',
                 message='Cannot create response while user is speaking.')),
            dict(type='input_audio_buffer.committed', item_id='next'),
        ])
        sent = []

        async def recv():
            return json.dumps(next(events))

        async def send(message):
            sent.append(json.loads(message)['type'])

        dialogue = QwenDialogue(SimpleNamespace(send=send, recv=recv),
                                tool_handler=lambda name, args: {})
        self.assertEqual(json.loads(await dialogue.recv())['item_id'], 'next')
        error = json.loads(await dialogue.recv())
        self.assertEqual(error['type'], 'error')
        self.assertEqual(error['error']['param'], 'response.create')
        from GuideBot.task.guide.qwen import QwenTourSession
        session = QwenTourSession.__new__(QwenTourSession)
        session.secret = 'fixture'
        session.report = Mock()
        self.assertEqual(session._decode(json.dumps(error))['type'], 'qwen.response_create_rejected')
        self.assertEqual(session._decode(await dialogue.recv())['item_id'], 'next')
        error['error']['message'] = 'Unrelated failure'
        with self.assertRaises(RuntimeError):
            session._decode(json.dumps(error))
        self.assertEqual(sent, ['conversation.item.create', 'response.create'])


class QwenInvalidTurnRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_matching_nonempty_transcript_is_recovered_once(self):
        for reverse in (False, True):
            sent = []

            async def send(message):
                sent.append(json.loads(message))

            dialogue = QwenDialogue(SimpleNamespace(send=send), invalid_turn_recovery=True)
            dialogue.muted = False
            await dialogue._recover_invalid_turn(dict(type='input_audio_buffer.speech_started', item_id='question'))
            invalid = dict(type='input_audio_buffer.speech_stopped', item_id='question', reason='turn_invalid')
            final = dict(type='conversation.item.input_audio_transcription.completed',
                         item_id='question', transcript='请问园区办公室在哪里？')
            for event in reversed((invalid, final)) if reverse else (invalid, final):
                await dialogue._recover_invalid_turn(event)
            await dialogue._recover_invalid_turn(final)
            self.assertEqual([event['type'] for event in sent],
                             ['conversation.item.create', 'response.create'])

            self.assertEqual(sent[0]['item']['content'][0]['text'], final['transcript'])

            for item, transcript, committed in (
                    ('empty', '  ', False),
                    ('unclear', 'Can I find the office here?', False),
                    ('short', '嗨。', False),
                    ('submitted', '园区有多少套公寓？', True)):
                await dialogue._recover_invalid_turn(dict(type='input_audio_buffer.speech_started', item_id=item))
                if committed:
                    await dialogue._recover_invalid_turn(dict(type='input_audio_buffer.committed', item_id=item))
                await dialogue._recover_invalid_turn(dict(invalid, item_id=item))
                await dialogue._recover_invalid_turn(dict(final, item_id=item, transcript=transcript))
            self.assertEqual(len(sent), 2)


class QwenFinalASRTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.incoming = asyncio.Queue()
        self.sent = []
        self.traces = []

        async def send(message):
            self.sent.append(json.loads(message))

        self.dialogue = QwenDialogue(
            SimpleNamespace(send=send, recv=self.incoming.get),
            turn_mode=None, answer_after_final_asr=True,
            trace=lambda kind, **data: self.traces.append((kind, data)),
            vocabulary={'香企驿站': 50}, max_history_turns=10,
        )
        self.put('session.created')
        self.put('session.updated', session={
            'turn_detection': None,
            'input_audio_transcription': {'corpus': {'vocabulary': {'香企驿站': 50}}},
        })
        await self.dialogue.initialize('园区知识')
        self.assertTrue(self.dialogue.hotwords_confirmed)
        self.assertEqual(self.sent[0]['session']['max_history_turns'], 10)
        self.assertEqual(self.sent[0]['session']['input_audio_transcription'],
                         {'corpus': {'vocabulary': {'香企驿站': 50}}})

    def put(self, event, **details):
        self.incoming.put_nowait(json.dumps(dict(type=event, **details)))

    async def start_turn(self):
        await self.dialogue.send('{"type":"input_audio_unmute.commit"}')
        await self.dialogue.send('{"type":"input_audio_buffer.append","audio":"AAA="}')
        await self.dialogue.send('{"type":"input_audio_buffer.commit"}')

    def responses(self):
        return [event['response'] for event in self.sent if event['type'] == 'response.create']

    async def test_matching_final_only_once_both_event_orders(self):
        for index, early in enumerate((False, True)):
            await self.start_turn()
            item = f'item-{index}'
            final = 'conversation.item.input_audio_transcription.completed'
            self.put(final, item_id='old' if not index else 'item-0', transcript='旧问题')
            self.put(final, transcript='缺少编号')
            if early:
                self.put(final, item_id=item, transcript='香企驿站做什么？')
            self.put('input_audio_buffer.committed', item_id=item)
            await self.dialogue.recv()
            if not early:
                self.assertEqual(len(self.responses()), index)
                self.put(final, item_id=item, transcript='香企驿站做什么？')
            self.assertEqual(json.loads(await self.dialogue.recv())['item_id'], item)
            self.put(final, item_id=item, transcript='重复')
            self.put('response.created', response={'id': f'reply-{index}'})
            await self.dialogue.recv()
            self.assertEqual(len(self.responses()), index + 1)
            self.assertIn('香企驿站做什么？', self.responses()[-1]['instructions'])
            self.assertIn('园区知识', self.responses()[-1]['instructions'])
        self.assertEqual(sum(e['type'] == 'input_audio_buffer.append' for e in self.sent), 2)
        self.assertFalse(any(e['type'] == 'conversation.item.create' for e in self.sent))

    async def test_invalid_final_prompts_and_unconfirmed_commit_reopens(self):
        for event, details in (
            ('completed', {'transcript': '  '}),
            ('failed', {}),
        ):
            await self.start_turn()
            self.put('input_audio_buffer.committed', item_id=event)
            await self.dialogue.recv()
            self.put('conversation.item.input_audio_transcription.' + event, item_id=event, **details)
            self.assertEqual(json.loads(await self.dialogue.recv())['type'],
                             'qwen.final_asr_retry_started')
            self.assertFalse(self.responses())
            self.assertFalse(self.dialogue.pending_asr)
        await self.start_turn()
        self.put('input_audio_buffer.committed', item_id='next-question')
        await self.dialogue.recv()
        self.put('conversation.item.input_audio_transcription.completed',
                 item_id='next-question', transcript='园区有哪些设施？')
        await self.dialogue.recv()
        self.assertEqual(len(self.responses()), 1)
        self.assertIn('园区有哪些设施？', self.responses()[0]['instructions'])
        await self.start_turn()
        self.put('input_audio_buffer.committed')
        self.put('conversation.item.input_audio_transcription.completed', transcript='缺少编号')
        receiver = asyncio.create_task(self.dialogue.recv())
        await asyncio.sleep(0)
        self.assertTrue(self.dialogue.pending_asr)
        await self.dialogue.retry_final_asr('commit_unconfirmed')
        receiver.cancel()
        await asyncio.gather(receiver, return_exceptions=True)
        from GuideBot.conversation.m260c import ReopenAudioDialogue
        with self.assertRaises(ReopenAudioDialogue):
            await self.start_turn()

    async def test_search_evidence_and_sources_are_independent(self):
        for i, (extra, evidence, results) in enumerate([
            ({}, 'not_reported', 'not_reported'),
            ({'usage': {'plugins': {'search': {'count': 0}}}}, 'reported_not_used', 'not_reported'),
            ({'usage': {'plugins': {'search': {'count': 2}}}}, 'reported_used', 'not_reported'),
            ({'usage': {'plugins': {'search': {'count': 2}}},
              'search_info': {'search_results': []}}, 'reported_used', 'results_empty'),
            ({'search_info': {'search_results': [{'title': '一', 'url': 'https://a.test/path?token=x'},
                                                 {'title': '二', 'url': 'https://b.test'}]}},
             'reported_used', 'results_present'),
        ]):
            self.put('response.done', response=dict(id=str(i), status='completed', **extra))
            await self.dialogue.recv()
            kind, summary = self.traces[-1]
            self.assertEqual(kind, 'qwen.search_summary')
            self.assertEqual(summary['response_id'], str(i))
            self.assertEqual(summary['search_status'], evidence)
            self.assertEqual(summary['result_status'], results)
        self.assertEqual(summary['source_count'], 2)
        self.assertIsNone(summary['search_count'])
        self.assertEqual(summary['sources'][0]['url'], 'https://a.test/path')

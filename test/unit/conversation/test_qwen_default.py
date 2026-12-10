"""Qwen production configuration and tour controls, without cloud or hardware."""
import asyncio
import json
from pathlib import Path
import queue
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from GuideBot.conversation.providers.qwen.session import QwenM260CSession, settings
from GuideBot.conversation.providers.qwen.protocol import QwenDialogue
from GuideBot.task.guide.qwen import QwenTourSession
from test.unit.tour.test_tour_interruption import AdapterTests


class QwenDefaultTests(unittest.TestCase):
    def test_speed_validation_and_provider_isolation(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'config.json'
            for rate in (.5, 1., 1.3, 2., False, float('nan'), .49, 2.01, 'fast'):
                path.write_text(json.dumps(dict(voice='longanqian_v3.1',speech_rate=rate)))
                with patch('GuideBot.conversation.providers.qwen.session.CONFIG',path), \
                     patch('GuideBot.conversation.providers.qwen.session.credentials',return_value={'secret':'fake'}), \
                     patch('GuideBot.conversation.providers.qwen.session.audio_settings',return_value={}), \
                     patch('GuideBot.conversation.providers.qwen.session.read_conversation_prompt',return_value='prompt'):
                    if type(rate) not in (int,float) or not .5<=rate<=2:
                        with self.assertRaises(ValueError):settings({})
                    else:
                        cfg=settings({})
                        self.assertEqual(cfg['speech_rate'],rate)
                        self.assertEqual(cfg['audio'],dict(listen_agc=True,listen_denoise=True))

    def test_consultant_and_voiceprint_candidate_use_smart_turn_by_default(self):
        with patch('GuideBot.conversation.providers.qwen.session.credentials', side_effect=dict), \
             patch('GuideBot.conversation.providers.qwen.session.audio_settings', return_value={}), \
             patch('GuideBot.conversation.providers.qwen.session.read_conversation_prompt', return_value=''):
            consultant = settings({'prompt_task': 'consultant'})
            guide = settings({'prompt_task': 'guide'})
        self.assertEqual(consultant['turn_mode'], 'smart_turn_v2')
        self.assertEqual(guide['turn_mode'], 'smart_turn_v2')
        consultant.update(url='wss://example.invalid', enable_search=False)
        session = SimpleNamespace(provider_options=consultant, qwen=consultant,
                                  secret='fake', handshake_timeout_s=1,
                                  _audio_trace=None, force_submit=False, speech_speed=1,
                                  _qwen_tools=lambda: None, _qwen_tool_handler=lambda: None,
                                  answer_after_final_asr=False)

        async def check():
            with patch('GuideBot.conversation.providers.qwen.session.connect', new=AsyncMock(return_value=Mock())):
                ordinary = await QwenM260CSession._open_qwen_dialogue(session)
                candidate = await QwenM260CSession._open_qwen_dialogue(session, voiceprint=True)
            self.assertEqual(ordinary.turn_mode, 'smart_turn_v2')
            self.assertEqual(candidate.turn_mode, 'smart_turn_v2')

        asyncio.run(check())

    def test_experiment_configuration_validation(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'realtime.json'
            with patch('GuideBot.conversation.providers.qwen.session.CONFIG', path), \
                 patch('GuideBot.conversation.providers.qwen.session.credentials', return_value={'secret': 'fake'}), \
                 patch('GuideBot.conversation.providers.qwen.session.audio_settings', return_value={}), \
                 patch('GuideBot.conversation.providers.qwen.session.read_conversation_prompt', return_value='prompt'):
                for history in (5, 10, 50):
                    path.write_text(json.dumps(dict(voice='test', max_history_turns=history,
                                                    vocabulary={'香企驿站': 50})))
                    cfg = settings({})
                    self.assertFalse(cfg['answer_after_final_asr'])
                    self.assertEqual(cfg['max_history_turns'], history)
                    self.assertEqual(cfg['hotwords'], ['香企驿站'])
                for key, values in (
                    ('max_history_turns', (0, -1, 51, True, '10')),
                    ('vocabulary', ([], {'香企驿站': 6}, {'香企驿站': True}, {'': 5})),
                    ('answer_after_final_asr', ('true', 1)),
                    ('final_asr_timeout_s', (0, True, float('inf'))),
                ):
                    for value in values:
                        path.write_text(json.dumps(dict(voice='test', **{key: value})))
                        with self.assertRaisesRegex(ValueError, key):
                            settings({})

    def test_tour_native_voice_and_local_interrupt_resume(self):
        with tempfile.TemporaryDirectory() as tmp, patch('GuideBot.conversation.m260c.WakeWord'):
            s=AdapterTests().session(tmp,QwenTourSession,qwen=dict(knowledge='facts',audio={},
                                      voice='longanqian_v3.1',speech_rate=1.3))
            self.assertIsInstance(s,QwenM260CSession)
            self.assertEqual(s.voice,'longanqian_v3.1');self.assertEqual(s.speech_speed,1.3)
            self.assertIsNone(s.agc)
            original=s.tour.output_id
            s._dispatch('question_begin')
            self.assertIsNone(s.tour.output_id)
            self.assertTrue(s._dialog_instructions().startswith(s.base_prompt+'\n\n'))
            self.assertNotIn('facts',s._dialog_instructions())
            s._dispatch('playback_drained',response_id=original)
            s._dispatch('question_finish')
            self.assertNotEqual(s.tour.output_id,original)
            s._dispatch('question_begin');s._dispatch('play_point',index=1)
            selected=s.tour.output_id
            self.assertTrue(s._question_cancelled())
            s._dispatch('question_finish');self.assertEqual(s.tour.output_id,selected)

    def test_native_speed_and_greeting_protocol(self):
        async def run():
            sent=[];events=asyncio.Queue()
            for e in [dict(type='session.created'),dict(type='session.updated',session=dict(turn_detection={'type':'smart_turn_v2'}))]:
                events.put_nowait(json.dumps(e))
            async def send(e):sent.append(json.loads(e))
            d=QwenDialogue(SimpleNamespace(send=send,recv=events.get),speech_rate=1.3)
            await d.initialize('facts')
            self.assertEqual(sent[0]['session']['speech_rate'],1.3)
            await d.send(json.dumps(dict(type='response.cancel')))
            self.assertEqual(len(sent),1)
            await d.send(json.dumps(dict(type='speech_text_buffer.commit',text='你好')))
            self.assertEqual(sent[-2]['item']['content'][0]['text'],'请原样说：你好')
            self.assertEqual(sent[-1]['type'],'response.create')
        asyncio.run(run())

    def test_final_asr_does_not_stop_upload_before_semantic_endpoint(self):
        async def run():
            s=QwenM260CSession.__new__(QwenM260CSession)
            s.loop=asyncio.get_running_loop();s.stopping=threading.Event();s.input_queue=queue.Queue()
            s.wake=Mock();s.speaker=Mock();s.report=Mock();s.on_event=Mock()
            s.audio_diagnostic=None;s.stats={'uploaded_bytes':0};s.current_turn=0;s.user_turns={};s.response_turns={}
            events=asyncio.Queue();uploads=[]
            async def listen(ws):
                s.audio_mode='listen';s.input_queue.put_nowait(bytes(640))
            s._listen=listen
            async def send(message):
                e=json.loads(message)
                if e['type']=='input_audio_buffer.append':
                    uploads.append(e)
                    if len(uploads)==1:
                        events.put_nowait(json.dumps(dict(type='conversation.item.input_audio_transcription.completed',item_id='u',transcript='还没说完')))
                        s.input_queue.put_nowait(bytes(640))
                    else:s.stopping.set()
            await asyncio.wait_for(s._turns(SimpleNamespace(send=send,recv=events.get),'listen'),1)
            self.assertEqual(len(uploads),2)
            self.assertTrue(any(c.args[0]['type']=='conversation.item.input_audio_transcription.completed' for c in s.on_event.call_args_list))
            self.assertEqual(s.current_turn,0)
        asyncio.run(run())

    def test_local_endpoint_timeout_requests_retry_and_reopens_listening(self):
        async def run():
            s = QwenM260CSession.__new__(QwenM260CSession)
            s.loop = asyncio.get_running_loop()
            s.stopping = threading.Event()
            s.input_queue = queue.Queue()
            s.wake = Mock()
            s.speaker = Mock()
            s.report = Mock()
            s.on_event = Mock()
            s._audio_trace = Mock()
            s.answer_after_final_asr = True
            s.provider_options = {'final_asr_timeout_s': .015}
            s.stats = {'uploaded_bytes': 0}
            s.current_turn = 0
            s.user_turns = {}
            s.endpoint = SimpleNamespace(
                started=True, samples=320, accept=lambda pcm: True,
                vad=SimpleNamespace(front=SimpleNamespace(start=0, samples=bytes(160))),
            )
            incoming = asyncio.Queue()
            sent = []

            async def listen(dialogue):
                s.audio_mode = 'listen'
                s.input_queue.put_nowait(bytes(640))

            async def send(message):
                event = json.loads(message)
                sent.append(event)
                if event['type'] == 'response.create':
                    s.stopping.set()

            dialogue = QwenDialogue(SimpleNamespace(send=send, recv=incoming.get),
                                    turn_mode=None, answer_after_final_asr=True)
            dialogue.muted = False
            s._listen = listen
            await asyncio.wait_for(s._turns(dialogue, 'listen'), 1)
            self.assertEqual([event['type'] for event in sent], [
                'input_audio_buffer.append', 'input_audio_buffer.commit', 'response.create'])
            self.assertIn('再说一遍', sent[-1]['response']['instructions'])
            self.assertTrue(dialogue.commit_unconfirmed)

        asyncio.run(run())

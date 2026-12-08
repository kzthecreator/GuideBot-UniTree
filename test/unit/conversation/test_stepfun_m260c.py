"""Provider swap must preserve M260C policy, audio continuity and late ASR safety."""
import asyncio
import audioop
import base64
import json
from pathlib import Path
import queue
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from GuideBot.conversation.stepfun.session import StepFunDialogue, StepFunM260CSession, settings
from GuideBot.conversation.doubao.session import DoubaoSession
from GuideBot.conversation.realtime import ServiceRealtimeSession
from GuideBot.conversation.speech_marks import SpeechMarks
from runtime.app.services import prepare, build_session, voice_provider


class StepFunAdapterTests(unittest.TestCase):
    def test_streaming_resample_is_continuous_and_mute_never_commits_speech(self):
        async def exercise():
            sent=[];wire=[]
            async def send(message):sent.append(json.loads(message))
            d=StepFunDialogue(SimpleNamespace(send=send),wire=lambda pcm,n,phase:wire.append((pcm,n,phase)))
            await d.send(json.dumps({'type':'input_audio_unmute.commit'}))
            a=(b'\x01\x00'*160+b'\x02\x00'*160);b=b'\x03\x00'*320
            for pcm in [a,b]:await d.send(json.dumps(dict(type='input_audio_buffer.append',audio=base64.b64encode(pcm).decode())))
            expected,_=audioop.ratecv(a+b,2,1,16000,24000,None)
            self.assertEqual(b''.join(r[0] for r in wire),expected)
            self.assertEqual([r[1:] for r in wire],[(320,1),(320,1)])
            count=len(sent);await d.send(json.dumps({'type':'input_audio_mute.commit'}))
            self.assertEqual(len(sent),count)
            self.assertNotIn('input_audio_buffer.commit',[r['type'] for r in sent])
            with self.assertRaises(RuntimeError):
                await d.send(json.dumps(dict(type='input_audio_buffer.append',audio=base64.b64encode(a).decode())))
            await d.send(json.dumps({'type':'input_audio_unmute.commit'}))
            await d.send(json.dumps(dict(type='input_audio_buffer.append',audio=base64.b64encode(a).decode())))
            self.assertEqual(wire[-1][0],audioop.ratecv(a,2,1,16000,24000,None)[0])
            self.assertEqual(wire[-1][2],2)
        asyncio.run(exercise())

    def test_normalizes_real_response_ids_commit_and_audio_completion(self):
        async def exercise():
            events=asyncio.Queue()
            for e in [dict(type='input_audio_buffer.committed',item_id='u'),
                      dict(type='response.created',response={'id':'real-r'}),
                      dict(type='response.audio.delta',response_id='real-r',delta='AAA='),
                      dict(type='response.audio_transcript.delta',response_id='real-r',delta='回答'),
                      dict(type='response.audio.done',response_id='real-r'),
                      dict(type='response.done',response={'id':'real-r','status':'completed'})]:events.put_nowait(json.dumps(e))
            d=StepFunDialogue(SimpleNamespace(recv=events.get))
            result=[json.loads(await d.recv()) for _ in range(4)]
            self.assertEqual([r['type'] for r in result],['input_audio_buffer.committed','response.output_audio.delta','response.output_text.delta','response.output_audio.done'])
            self.assertTrue(all(r['response_id']=='real-r' for r in result[1:]))
        asyncio.run(exercise())

    def test_server_vad_handshake_is_confirmed_without_forced_commit(self):
        async def exercise():
            events=asyncio.Queue();sent=[]
            for e in [dict(type='session.created'),dict(type='session.updated',session={'model':'stepaudio-3-realtime-preview','turn_detection':{'type':'server_vad'}})]:events.put_nowait(json.dumps(e))
            async def send(value):sent.append(json.loads(value))
            d=StepFunDialogue(SimpleNamespace(send=send,recv=events.get))
            await d.initialize('园区资料','jingdiannvsheng',4999)
            self.assertEqual(len(sent),1)
            self.assertEqual(sent[0]['session']['turn_detection']['type'],'server_vad')
            self.assertEqual(sent[0]['session']['turn_detection']['energy_awakeness_threshold'],4999)
        asyncio.run(exercise())

    def test_error_credentials_are_redacted(self):
        s=StepFunM260CSession.__new__(StepFunM260CSession);s.secret='private-token'
        with self.assertRaises(RuntimeError) as caught:
            s._decode(json.dumps(dict(type='error',error={'message':'private-token invalid'})))
        self.assertNotIn('private-token',str(caught.exception))

    def test_default_conversation_factory_uses_shared_qwen_frontend(self):
        prepared=dict(secret='dummy',instructions='local facts',vector_store_id=None,audio={})
        with patch('GuideBot.conversation.qwen.session.settings',return_value=prepared) as settings:
            self.assertIs(prepare(dict(service='conversation')),prepared)
            settings.assert_called_once()
        with patch('GuideBot.conversation.qwen.session.QwenM260CSession') as factory:
            build_session(dict(service='conversation'),Path('/tmp/not-opened'),prepared,None)
            self.assertIs(factory.call_args.kwargs['qwen'],prepared)
        self.assertEqual(voice_provider({'service':'tour'}),'qwen')
        self.assertEqual(voice_provider({'service':'conversation','voice_provider':'doubao'}),'doubao')

    def test_wire_counts_remain_correct_when_audio_recording_is_disabled(self):
        s=StepFunM260CSession.__new__(StepFunM260CSession)
        s.diagnose_audio=False;s.wire_samples=s.wire_input_samples=0
        s._wire_audio(bytes(958),320,1)
        s._wire_audio(bytes(960),320,1)
        self.assertEqual(s.wire_samples,959)
        self.assertEqual(s.wire_input_samples,640)

    def test_result_reports_actual_provider_and_wire_rate(self):
        s=StepFunM260CSession.__new__(StepFunM260CSession)
        s.wire_samples=479;s.wire_wave=Mock();s.wire_index=Mock()
        wave,index=s.wire_wave,s.wire_index
        with patch('GuideBot.conversation.m260c.M260CSession.stop',return_value=dict(uploaded_bytes=640)):
            result=s.stop()
        self.assertEqual(result['model'],'stepaudio-3-realtime-preview')
        self.assertEqual(result['cloud_rate'],24000)
        self.assertEqual(result['frontend_rate'],16000)
        self.assertEqual(result['uploaded_bytes'],958)
        self.assertEqual(result['uploaded_frontend_bytes'],640)
        wave.close.assert_called_once();index.close.assert_called_once()

    def test_requested_retrieval_cannot_silently_disappear_in_handshake(self):
        async def exercise():
            events=asyncio.Queue()
            events.put_nowait(json.dumps(dict(type='session.updated',session={'turn_detection':{'type':'server_vad'},'tools':None})))
            d=StepFunDialogue(SimpleNamespace(recv=events.get))
            with self.assertRaisesRegex(RuntimeError,'knowledge store'):
                await d.initialize('facts','jingdiannvsheng',4999,'kb-requested')
        asyncio.run(exercise())

    def test_settings_keep_greeting_and_gesture_lead_without_doubao_auth(self):
        with patch('GuideBot.conversation.stepfun.session.load_secret',return_value='step-secret'), \
             patch('GuideBot.conversation.stepfun.session.audio_settings',return_value={'asr_model':'unused'}), \
             patch('GuideBot.conversation.stepfun.session.park_knowledge',return_value='facts'), \
             patch('GuideBot.conversation.stepfun.session.read_conversation_prompt',return_value='prompt'), \
             patch.dict('os.environ',{'GUIDEBOT_STEPFUN_PLAYBACK_LEAD_MS':'250','GUIDEBOT_VOICE_GREETING':'1'}):
            result=settings({})
        self.assertEqual(result['lead_ms'],250)
        self.assertEqual(result['secret'],'step-secret')
        self.assertIn('facts',result['instructions'])
        self.assertTrue(result['greeting'])

    def test_construction_with_gestures_keeps_shared_frontend_and_delay(self):
        captured={}
        def base_init(s,*args,**kwargs):
            captured.update(kwargs);s.gesture_enabled=True;s.speaker=Mock()
        prepared=dict(audio={},greeting=True,lead_ms=250)
        with patch('GuideBot.conversation.m260c.WakeWord'), \
             patch.object(ServiceRealtimeSession,'__init__',base_init):
            s=StepFunM260CSession('dummy',Path('/tmp/not-opened'),stepfun=prepared,gestures=True)
        self.assertFalse(captured['aec']);self.assertFalse(captured['agc'])
        self.assertIsNone(captured['mic_gate_dbfs'])
        self.assertEqual(s.speaker.initial_delay_s,.25)
        self.assertEqual(s.input_rate,16000)
        self.assertIsNone(s.speech_marks.active)

    def test_committed_then_late_asr_does_not_block_next_question(self):
        async def exercise():
            s=StepFunM260CSession.__new__(StepFunM260CSession)
            s.loop=asyncio.get_running_loop();s.stopping=threading.Event();s.input_queue=queue.Queue()
            s.wake=Mock();s.speaker=Mock();s.speaker.pending_response_ids.return_value=set();s.speaker.is_playing.return_value=False
            s.report=Mock();s.on_event=Mock();s.audio_diagnostic=None;s.stats={'uploaded_bytes':0}
            s.current_turn=0;s.response_turns={};s.user_turns={};rows=[]
            s.speech_marks=SpeechMarks(lambda kind,**f:rows.append(dict(type=kind,**f)))
            events=asyncio.Queue();sent=[];listens=0;uploads=0
            async def send(message):
                nonlocal listens,uploads
                e=json.loads(message);sent.append(e)
                if e['type']=='input_audio_buffer.clear':
                    listens+=1;s.mark_speech()
                    if listens==2:events.put_nowait(json.dumps(dict(type='conversation.item.input_audio_transcription.completed',item_id='u1',transcript='上一问')))
                    s.input_queue.put_nowait(b'\x01\x00'*320)
                if e['type']=='input_audio_buffer.append':
                    uploads+=1
                    if uploads==1:
                        for item in [dict(type='input_audio_buffer.committed',item_id='u1'),
                                     dict(type='response.created',response={'id':'real-r1'}),
                                     dict(type='response.audio.delta',response_id='real-r1',delta='AAA='),
                                     dict(type='response.done',response={'id':'real-r1','status':'completed'})]:events.put_nowait(json.dumps(item))
                    else:s.stopping.set()
            d=StepFunDialogue(SimpleNamespace(send=send,recv=events.get))
            await asyncio.wait_for(s._turns(d,'listen'),1)
            self.assertEqual(uploads,2);self.assertEqual(s.stats['uploaded_bytes'],1280)
            self.assertEqual(s.current_turn,1)
            created=[c.args[0] for c in s.on_event.call_args_list if c.args[0]['type']=='response.created']
            self.assertEqual(created[0]['response']['id'],'real-r1')
            self.assertNotIn('input_audio_buffer.commit',[r['type'] for r in sent])
            self.assertTrue(any(r['type']=='end' and r['reason']=='cloud_reply' for r in rows))
            s.speaker.cancel.assert_not_called();s.wake.detect.assert_not_called()
        asyncio.run(exercise())

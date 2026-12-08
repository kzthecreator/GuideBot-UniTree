"""Explicit submission ends on ordered uploaded PCM, never on Enter."""
import asyncio
import base64
import json
import queue
from pathlib import Path
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from GuideBot.conversation.providers.doubao.session import DoubaoSession
from GuideBot.conversation.providers.stepfun.session import StepFunDialogue, StepFunM260CSession
from GuideBot.conversation.speech_marks import SpeechMarks
from GuideBot.conversation.processing.endpoint import SpeechEndpoint
from runtime.app.launcher import parser
from runtime.app.services import validate_options, build_session


class ForceSubmitTests(unittest.TestCase):
    def test_provider_prompt_is_read_verbatim_without_heading_extraction(self):
        from GuideBot.conversation.knowledge import read_conversation_prompt
        with tempfile.TemporaryDirectory() as root:
            prompt=Path(root)/'task/guide/providers/qwen/prompt.md'
            prompt.parent.mkdir(parents=True)
            for text in ('角色说明\n## 知识库\n事实\n## 其他\n风格','只有角色说明',''):
                prompt.write_text(text,encoding='utf-8')
                self.assertEqual(read_conversation_prompt(root,provider='qwen',task='guide'),text)
            prompt.unlink()
            with self.assertRaises(FileNotFoundError):
                read_conversation_prompt(root,provider='qwen',task='guide')

    def test_stepfun_preparation_accepts_existing_empty_or_plain_prompt_without_knowledge(self):
        from GuideBot.conversation.providers.stepfun.session import settings
        from GuideBot.conversation.knowledge import read_conversation_prompt
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'task/consultant/providers/stepfun';path.mkdir(parents=True)
            prompt=path/'prompt.md'
            for text in ('','只聊天，不需要园区资料'):
                prompt.write_text(text,encoding='utf-8')
                with patch('GuideBot.conversation.m260c.USER_CONFIG_DIRECTORY',Path(root)), \
                     patch('GuideBot.conversation.providers.stepfun.session.read_conversation_prompt',side_effect=lambda **kwargs:read_conversation_prompt(root,**kwargs)), \
                     patch('GuideBot.conversation.providers.stepfun.session.load_secret',return_value='test'), \
                     patch('GuideBot.conversation.providers.stepfun.session.audio_settings',return_value={}), \
                     patch('GuideBot.conversation.providers.stepfun.session.voice',return_value='voice'):
                    prepared=settings({})
                self.assertEqual(prepared['knowledge'],'')
                self.assertEqual(prepared['instructions'].strip(),text)

    def test_flags_and_factory(self):
        self.assertFalse(parser().parse_args([]).force_submit)
        self.assertFalse(parser().parse_args(['--no-force-submit']).force_submit)
        for provider in ['doubao', 'stepfun']:
            options=vars(parser().parse_args(['--service','conversation','--voice-provider',provider,'--force-submit']))
            self.assertTrue(options['force_submit'])
            cls=('GuideBot.conversation.providers.doubao.session.DoubaoSession' if provider=='doubao'
                 else 'GuideBot.conversation.providers.stepfun.session.StepFunM260CSession')
            with patch(cls) as factory:
                build_session(options,'/tmp/unused',dict(secret='dummy',vector_store_id=None,instructions='facts'),None)
                self.assertTrue(factory.call_args.kwargs['force_submit'])
        self.assertEqual(validate_options(dict(service='competition',voice_provider='stepfun',force_submit=True)),'competition')

    def test_explicit_handshake_and_once_only_protocol(self):
        async def run():
            sent=[];events=asyncio.Queue()
            async def send(value):sent.append(json.loads(value))
            for event in [dict(type='session.created'),dict(type='session.updated',session={'turn_detection':None})]:
                events.put_nowait(json.dumps(event))
            d=StepFunDialogue(SimpleNamespace(send=send,recv=events.get),force_submit=True)
            await d.initialize('facts','voice',4999)
            self.assertIsNone(sent[0]['session']['turn_detection'])
            for phase in range(2):
                for kind in ['input_audio_unmute.commit','input_audio_buffer.append','input_audio_buffer.commit']:
                    await d.send(json.dumps(dict(type=kind,audio=base64.b64encode(bytes(640)).decode())))
                self.assertEqual([e['type'] for e in sent[-4:]],['input_audio_buffer.clear','input_audio_buffer.append','input_audio_buffer.commit','response.create'])
                with self.assertRaises(RuntimeError):await d.send(json.dumps(dict(type='input_audio_buffer.commit')))
                with self.assertRaises(RuntimeError):await d.send(json.dumps(dict(type='input_audio_buffer.append',audio='')))
                await d.send(json.dumps(dict(type='input_audio_mute.commit')))
        asyncio.run(run())

    def test_forced_handshake_rejects_server_vad(self):
        async def run():
            for session in [{}, {'turn_detection':{}}, {'turn_detection':False},
                            {'turn_detection':{'type':'server_vad'}},
                            {'turn_detection':{'type':'unknown'}}]:
                events=asyncio.Queue()
                events.put_nowait(json.dumps(dict(type='session.updated',session=session)))
                d=StepFunDialogue(SimpleNamespace(recv=events.get),force_submit=True)
                with self.assertRaisesRegex(RuntimeError,'did not disable server_vad'):
                    await d.initialize('facts','voice',4999)
        asyncio.run(run())

    def test_forced_handshake_accepts_real_stepfun_disabled_vad_echo(self):
        async def run():
            sent=[];events=asyncio.Queue()
            async def send(value):sent.append(json.loads(value))
            events.put_nowait(json.dumps(dict(type='session.created')))
            events.put_nowait(json.dumps(dict(type='session.updated',session={
                'model':'stepaudio-3-realtime-preview','turn_detection':{'type':''}})))
            d=StepFunDialogue(SimpleNamespace(send=send,recv=events.get),force_submit=True)
            await d.initialize('facts','voice',4999)
            self.assertIsNone(sent[0]['session']['turn_detection'])
        asyncio.run(run())

    def test_ordered_tail_before_commit_then_second_round_and_late_asr(self):
        for provider in [DoubaoSession,StepFunM260CSession]:
            for empty_reply in [False,True]:
                with self.subTest(provider=provider,empty_reply=empty_reply):
                    asyncio.run(self.exercise(provider,empty_reply))

    async def exercise(self,provider,empty_reply):
        s=provider.__new__(provider)
        s.loop=asyncio.get_running_loop();s.stopping=threading.Event();s.input_queue=queue.Queue()
        s.wake=Mock();s.speaker=Mock();s.speaker.pending_response_ids.return_value=set();s.speaker.is_playing.return_value=False
        s.report=Mock();s.on_event=Mock();s.audio_diagnostic=None;s.stats={'uploaded_bytes':0}
        s.current_turn=0;s.response_turns={};s.user_turns={};s.force_submit=True
        s.speech_marks=SpeechMarks(lambda *a,**k:None)
        class Endpoint:
            def reset(self):self.started=False;self.samples=0;self.calls=0
            def accept(self,pcm):
                self.calls+=1;self.started=True;self.samples+=len(pcm)//2
                return self.calls==2
        s.endpoint=Endpoint()
        events=asyncio.Queue();sent=[];rounds=0;uploads=[]
        first=b'\x01\x00'*320;tail=bytes(640);stale=b'\x09\x00'*320
        async def send(message):
            nonlocal rounds
            e=json.loads(message);sent.append(e['type'])
            if e['type']=='input_audio_unmute.commit':
                rounds+=1
                if rounds==2 and empty_reply:
                    s.stopping.set();return
                for pcm in [first,tail,stale]:s.input_queue.put_nowait(pcm)
                # Start/end marks while force mode is enabled still do not submit.
                s.mark_speech();s.mark_speech()
                self.assertNotEqual(sent[-1],'input_audio_buffer.commit')
                if rounds==2 and provider is StepFunM260CSession:
                    events.put_nowait(json.dumps(dict(type='conversation.item.input_audio_transcription.completed',item_id='u1',transcript='late')))
            elif e['type']=='input_audio_buffer.append':uploads.append(base64.b64decode(e['audio']))
            elif e['type']=='input_audio_buffer.commit':
                self.assertEqual(uploads[-2:],[first,tail])
                if rounds==2:s.stopping.set();return
                if provider is StepFunM260CSession:
                    events.put_nowait(json.dumps(dict(type='input_audio_buffer.committed',item_id='u1')))
                if not empty_reply:
                    events.put_nowait(json.dumps(dict(type='response.output_text.delta',delta='answer',response_id='r1')))
                events.put_nowait(json.dumps(dict(type='response.output_audio.done',response_id='r1')))
        ws=SimpleNamespace(send=send,recv=events.get)
        result=await asyncio.wait_for(s._turns(ws,'listen'),1)
        if empty_reply:
            self.assertEqual(result,'listen')
            s.stopping.set()
        self.assertEqual(uploads,([first,tail] if empty_reply else [first,tail,first,tail]))
        self.assertEqual(sent.count('input_audio_buffer.commit'),1 if empty_reply else 2)
        self.assertNotIn(stale,uploads)
        if not empty_reply:self.assertEqual(rounds,2)

    def test_vad_frames_once_only_and_reset(self):
        # Fake native classifier tests 20ms -> 512 sample framing without a model dependency.
        v=SpeechEndpoint.__new__(SpeechEndpoint)
        class Native:
            def reset(self):self.chunks=[]
            def accept_waveform(self,a):self.chunks.append(a)
            def is_speech_detected(self):return bool(self.chunks)
            def empty(self):return len(self.chunks)<2
        v.vad=Native();v.reset()
        self.assertFalse(v.accept(bytes(640)));self.assertFalse(v.accept(bytes(640)))
        self.assertFalse(v.accept(bytes(640)));self.assertTrue(v.accept(bytes(640)))
        self.assertTrue(v.started);self.assertFalse(v.accept(bytes(640)))
        self.assertEqual([len(c) for c in v.vad.chunks],[512,512])
        v.reset();self.assertFalse(v.started);self.assertEqual(v.samples,0)

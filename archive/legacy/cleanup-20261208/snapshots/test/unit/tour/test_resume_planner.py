"""Experimental tool resume fences and punctuation boundaries, no API/devices."""
import asyncio
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from GuideBot.task.guide.resume_planner import ResumePlanner
from GuideBot.conversation.providers.qwen.protocol import QwenDialogue
from runtime.app.services import validate_options


class ResumePlannerTests(unittest.TestCase):
    def planner(self,root):
        root=Path(root);(root/'point_0.wav').write_bytes(b'fake-original')
        text='甲乙，丙丁。甲乙，戊己。'
        offsets=[i for i,c in enumerate(text) if c not in '，。']
        data=dict(audio='point_0.wav',audio_sha256=hashlib.sha256(b'fake-original').hexdigest(),
            text=text,point_id='point_0',duration_s=8.,units=[dict(text=text[o],text_offset=o,
            start=i+.1,end=i+.8) for i,o in enumerate(offsets)])
        (root/'point_0.timestamps.json').write_text(json.dumps(data))
        return ResumePlanner(root/'point_0.timestamps.json')

    def test_frozen_context_and_repeated_phrase_are_unambiguous(self):
        with tempfile.TemporaryDirectory() as root:
            p=self.planner(root);token=p.interrupt(2.5)
            result=p.call('context',token)
            self.assertEqual(result['spoken_prefix'],'甲乙，丙')
            self.assertEqual(set(result),{'ok','interruption_id','point_id','spoken_prefix'})
            result=p.call('plan',token,resume_text='丙丁。甲乙，戊己。')
            self.assertTrue(result['ok']);self.assertEqual(result['text_offset'],3)
            self.assertEqual(p.call('context',token)['spoken_prefix'],'甲乙，丙')

    def test_no_mid_word_plan_or_stale_interruption(self):
        with tempfile.TemporaryDirectory() as root:
            p=self.planner(root);first=p.interrupt(4.)
            self.assertEqual(p.call('plan',first,'point_0:3')['error'],'read_context_first')
            p.call('context',first)
            self.assertFalse(p.call('plan',first,'point_0:1')['ok'])
            p.call('plan',first,'point_0:3')
            second=p.interrupt(5.)
            self.assertIsNone(p.selected)
            self.assertFalse(p.call('plan',first,'point_0:3')['ok'])
            p.call('context',second);p.call('plan',second,'point_0:6')
            p.cancel();self.assertFalse(p.call('plan',second,'point_0:6')['ok'])

    def test_text_plan_requires_unique_punctuation_start_in_spoken_region(self):
        with tempfile.TemporaryDirectory() as root:
            p=self.planner(root);token=p.interrupt(2.5)
            p.call('context',token)
            for text,error in [('甲乙','ambiguous_text'),('乙，丙','not_punctuation_boundary'),
                               ('不存在','text_not_found'),('戊己','future_boundary')]:
                self.assertEqual(p.call('plan',token,resume_text=text)['error'],error)
                self.assertIsNone(p.selected)
            self.assertEqual(p.call('plan',token,'point_0:6')['error'],'future_boundary')
            self.assertTrue(p.call('plan',token,resume_text='丙丁')['ok'])
            p.interrupt(5.)
            self.assertEqual(p.call('plan',token,resume_text='丙丁')['error'],'stale_interruption')

    def test_audio_changed_invalidates_timestamps(self):
        with tempfile.TemporaryDirectory() as root:
            self.planner(root);(Path(root)/'point_0.wav').write_bytes(b'changed')
            with self.assertRaises(ValueError):ResumePlanner(Path(root)/'point_0.timestamps.json')

    def test_experiment_is_explicit_qwen_tour_voice_only(self):
        self.assertEqual(validate_options(dict(service='tour',tour_resume_planner=True)),'tour')
        for options in [dict(service='conversation'),dict(service='tour',voice_provider='stepfun'),
                        dict(service='tour',gestures=True)]:
            with self.assertRaises(ValueError):validate_options(dict(options,tour_resume_planner=True))

    def test_tool_rounds_do_not_end_reply_and_duplicate_calls_execute_once(self):
        async def run():
            q=asyncio.Queue();sent=[];calls=[]
            async def send(s):sent.append(json.loads(s))
            d=QwenDialogue(SimpleNamespace(send=send,recv=q.get),tools=[{'type':'function','name':'tour_resume'}],
                           tool_handler=lambda name,args:calls.append((name,args)) or {'ok':True})
            item=dict(type='function_call',call_id='call1',name='tour_resume',arguments='{"action":"context"}')
            for e in [dict(type='response.function_call_arguments.done',**{k:v for k,v in item.items() if k!='type'}),
                      dict(type='response.output_item.done',item=item),
                      dict(type='response.done',response=dict(status='completed',output=[item])),
                      dict(type='response.created',response={'id':'answer'}),
                      dict(type='response.audio.delta',delta='AAA=',response_id='answer'),
                      dict(type='response.done',response=dict(id='answer',status='completed'))]:
                q.put_nowait(json.dumps(e))
            self.assertTrue(json.loads(await d.recv())['pending_search'])
            self.assertEqual(json.loads(await d.recv())['type'],'response.created')
            self.assertEqual(json.loads(await d.recv())['type'],'response.output_audio.delta')
            self.assertEqual(json.loads(await d.recv())['type'],'response.output_audio.done')
            self.assertEqual(len(calls),1)
            self.assertEqual([e['type'] for e in sent],['conversation.item.create','response.create'])
        asyncio.run(run())

    def test_terminal_plan_does_not_generate_extra_confirmation(self):
        async def run():
            q=asyncio.Queue();sent=[]
            async def send(s):sent.append(json.loads(s))
            d=QwenDialogue(SimpleNamespace(send=send,recv=q.get),tool_handler=lambda *args:dict(ok=True,_finish_response=True))
            call=dict(type='function_call',call_id='plan',name='tour_resume',arguments='{}')
            q.put_nowait(json.dumps(dict(type='response.done',response=dict(id='r',status='completed',output=[call]))))
            result=json.loads(await d.recv())
            self.assertEqual(result['type'],'response.output_audio.done')
            self.assertEqual(len(sent),1)
            self.assertNotIn('_finish_response',sent[0]['item']['output'])
        asyncio.run(run())

    def test_no_plan_pauses_in_controller_before_finish(self):
        from GuideBot.task.guide.qwen_resume_experiment import QwenResumeExperiment
        async def run():
            s=QwenResumeExperiment.__new__(QwenResumeExperiment)
            s.tour=SimpleNamespace(point={'id':'p'},phase='NARRATING')
            s.planners={'p':SimpleNamespace(selected=None)}
            s.last_snapshot=dict(interaction='INTERRUPT_PENDING')
            s._finish_speech_marks=Mock();s.report=Mock();events=[]
            async def event(kind):events.append(kind)
            s._tour_event=event
            await s._finish_question()
            self.assertEqual(events,['planner_pause','question_finish'])
        asyncio.run(run())

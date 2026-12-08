"""An empty false-wake timeout must resume locally without skipping narration."""
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from GuideBot.asset_store import AssetStore
from GuideBot.task.guide.function_resume import FunctionResumeMixin
from GuideBot.task.guide.resume_planner import ResumePlanner

class Base:
    async def _finish_question(self):
        await self._tour_event('question_finish')
    def on_event(self,event):
        pass

class Harness(FunctionResumeMixin,Base):
    def __init__(self):
        asset=AssetStore().get('guide_point1_sandbox')
        self.planners={'point_1':ResumePlanner(asset['path']/'timestamps.json')}
        self.tour=SimpleNamespace(phase='NARRATING',point={'id':'point_1'})
        self.question_content_seen=False
        self.answer_audio_since_context=False
        self.events=[]
        self.report=Mock()
    async def _tour_event(self,kind):
        self.events.append(kind)
        if kind=='planner_pause':self.tour.phase='PAUSED'

class EmptyQuestionTests(unittest.TestCase):
    def test_false_wake_without_question_resumes_from_preceding_punctuation(self):
        s=Harness();s.planner.interrupt(39.1125)
        asyncio.run(s._finish_question())
        self.assertEqual(s.events,['question_finish'])
        self.assertIsNotNone(s.planner.selected)
        previous=[b for b in s.planner.boundaries.values() if b['audio_offset_s']<=39.1125]
        self.assertEqual(s.planner.selected,max(previous,key=lambda b:b['audio_offset_s']))
    def test_recognized_question_without_cloud_plan_still_pauses(self):
        s=Harness();s.planner.interrupt(39.1125)
        s.on_event(dict(type='conversation.item.input_audio_transcription.completed',transcript='这里有多少企业'))
        asyncio.run(s._finish_question())
        self.assertEqual(s.events,['planner_pause','question_finish'])
        self.assertIsNone(s.planner.selected)
    def test_cloud_answer_without_plan_still_pauses(self):
        s=Harness();s.planner.interrupt(39.1125)
        s.on_event(dict(type='response.audio.delta',delta='fixture'))
        asyncio.run(s._finish_question())
        self.assertIn('planner_pause',s.events)

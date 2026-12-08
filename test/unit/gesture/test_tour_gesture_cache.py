"""Reject stale or malformed prepared motion before it reaches playback."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from GuideBot.actions.catalog import Catalog, units_for
from GuideBot.actions.semantic import instructions
from GuideBot.actions.semantic_planner import SemanticPlanner
from GuideBot.actions.service import GestureService
from GuideBot.task.guide.gestures import compile_segment, load_gestures, signature, validate_segment

class TourGestureCacheTests(unittest.TestCase):
    def setUp(self):
        self.catalog=Catalog()
        text='最后介绍这台机器人，也就是我啦。'
        row=dict(action='R_Draw_In_Hold',keyframes=[dict(frame=1,quote=dict(text='我啦',occurrence=1))],hold_s=0)
        self.segment=compile_segment(text,[row],[dict(start=i*.6,end=i*.6+.4)
                    for i,_ in enumerate(units_for(text))],self.catalog)

    def test_preplan_has_separate_visible_prompt_and_larger_limit(self):
        for mode,limit,prompt in [('stream',3,'actions/prompt.md'),('preplan',100,'actions/preplan_prompt.md')]:
            planner=SemanticPlanner(self.catalog,mode=mode,api_key='test')
            self.assertEqual(planner.max_actions,limit)
            self.assertEqual(planner.instruct,instructions(self.catalog,prompt))
            planner.close()

    def test_cache_signature_and_timing_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            bundle=dict(path=Path(directory),audio={'s':dict(duration_s=20,sha256='audio')},
                        definition=dict(bundle_id='bundle',points=[dict(segments=[dict(key='s',text=self.segment['text'])])]))
            value=dict(version=1,signature=signature(bundle,self.catalog),segments={'s':self.segment})
            path=Path(directory)/'gestures.json'
            path.write_text(json.dumps(value))
            self.assertIsNotNone(load_gestures(bundle,self.catalog))
            with patch('GuideBot.task.guide.gestures.instructions',return_value='changed prompt'):
                with self.assertRaises(ValueError):load_gestures(bundle,self.catalog)
            bundle['audio']['s']['sha256']='changed'
            with self.assertRaises(ValueError):load_gestures(bundle,self.catalog)
            bundle['audio']['s']['sha256']='audio'
            value['segments']['s']['anchors'][0]['start']=-1
            path.write_text(json.dumps(value))
            with self.assertRaises(ValueError):load_gestures(bundle,self.catalog)

    def test_invalid_prepared_data_does_not_install_partial_reply(self):
        for mutation in ('missing','nan','overlap'):
            segment=copy.deepcopy(self.segment)
            if mutation=='missing':segment['anchors'].pop()
            elif mutation=='nan':segment['anchors'][0]['start']=float('nan')
            else:segment['plans']*=2
            with self.assertRaises(ValueError):validate_segment(segment,self.catalog)
            with tempfile.TemporaryDirectory() as directory:
                service=GestureService(directory,planner=type('Fake',(),{'semantic':True})())
                service._prepared('r',json.dumps(segment))
                self.assertNotIn('r',service.replies)
                self.assertNotIn('r',service.scheduler.replies)

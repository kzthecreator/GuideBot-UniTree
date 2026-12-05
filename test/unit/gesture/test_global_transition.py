"""Global 500ms contract across prompts, live dispatch and cached frames."""
import json,os,unittest
from pathlib import Path
from unittest.mock import patch
from GuideBot.gesture.catalog import Catalog,minimal_document,messages,units_for
from GuideBot.gesture.semantic import instructions,bind_keyframes,Chunk
from GuideBot.gesture.scheduler import Scheduler
from GuideBot.gesture.timing import phases,compile_intent
from runtime.app.workers.motion_executor import MotionExecutor
class GlobalTransitionTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.catalog=Catalog()
 def test_default_contract_ignores_old_policy_flags_and_asset_phase_ratios(self):
  for flag in ('','legacy','core_v2'):
   with patch.dict(os.environ,{'GUIDEBOT_MOTION_TIMING_POLICY':flag}):
    for name,a in self.catalog.assets.items():
     self.assertEqual(phases(a)[0],.5,name);self.assertEqual(phases(a)[2],0,name)
     self.assertEqual(self.catalog.execution_timing(name)['minimum_transition_s'],.7)
 def test_every_llm_prompt_and_registry_exposes_identical_timing(self):
  for mode in ('stream','preplan'):
   prompt=instructions(self.catalog,'actions/'+('prompt.md' if mode=='stream' else 'preplan_prompt.md'))
   rows=json.loads(prompt.rsplit('\n',1)[1]);self.assertEqual(len(rows),32)
   self.assertNotIn('：1秒入口',prompt);self.assertNotIn('共同使用统一核心时间比例',prompt)
   for row in rows:self.assertEqual(row['execution_timing']['transition_s'],.7 if mode=='stream' else .5);self.assertEqual(row['execution_timing']['minimum_hold_s'],0)
  for mode in ('stream','whole_text_preplan'):
   text=messages(self.catalog,dict(timing_contract='semantic_keyframes',planning_mode=mode,text='测试'))[0]['content']
   self.assertIn('固定0.7秒' if mode=='stream' else '0.5～1秒',text);self.assertNotIn('每次动作切换固定1秒',text)
  for row in minimal_document(self.catalog)['actions']:self.assertEqual(row['execution_timing']['transition_s'],.5)
 def test_live_multi_anchor_intervals_survive_executor(self):
  text='今天我们欢迎各位来宾参观园区展示内容。';units=units_for(text);clock=[100.];events=[]
  s=Scheduler(self.catalog,lambda kind,**v:events.append((kind,v)),clock=lambda:clock[0]);s.text('r',text)
  plan=self.catalog.validate(dict(action='B_Single_Emphasis',keyframes=[dict(frame=0,unit=5),dict(frame=1,unit=7),dict(frame=2,unit=13)],hold_s=0),range(len(units)),[])
  s.add('r',plan,units);s.alignment('r',dict(version=1,anchors=[dict(index=i,**u,start=i*.5) for i,u in enumerate(units)]));s.playback('r',100.)
  clock[0]=101.95;s.tick();event=next(v for k,v in events if k=='gesture.command')
  self.assertAlmostEqual(event['arrival_monotonic']-event['start_monotonic'],.7)
  self.assertEqual(event['frame_durations_s'],[1.,3.])
  step=MotionExecutor(self.catalog,clock=lambda:clock[0]).sequence(event)['序列']['steps'][0]
  self.assertEqual(step['transition_ms'],700);self.assertEqual(step['core_weights'],[1.,3.])
 def test_listening_pose_uses_same_transition_with_separate_transport_margin(self):
  events=[];s=Scheduler(self.catalog,lambda kind,**v:events.append((kind,v)),clock=lambda:100.)
  s.request_base_pose();event=next(v for k,v in events if k=='gesture.command')
  self.assertAlmostEqual(event['arrival_monotonic']-event['start_monotonic'],.7)
  step=MotionExecutor(self.catalog,clock=lambda:100.).sequence(event)['序列']['steps'][0]
  self.assertEqual(step['transition_ms'],700)
 def test_cached_nonuniform_frames_do_not_collapse_to_uniform_core(self):
  from test.tools.gesture.audio_buttons import prepared_timeline
  rows=[dict(action='B_Single_Emphasis',start_s=1.,arrival_s=1.5,core_s=3.5,hold_s=0.,end_s=5.1,frame_durations_s=[1.,2.5])]
  p=prepared_timeline(rows,self.catalog);plan=p['plans'][0]
  timing=compile_intent(self.catalog.assets[plan['action']],plan['keyframes'],{a['index']:a for a in p['anchors']},0)
  self.assertEqual(timing['frame_durations_s'],[1.,2.5])
if __name__=='__main__':unittest.main()

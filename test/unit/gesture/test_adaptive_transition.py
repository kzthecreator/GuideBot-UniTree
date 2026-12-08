"""Adaptive offline entries preserve anchors; live entries remain fixed."""
import unittest
from GuideBot.actions.core_timing import adaptive_transition,compile_core
class AdaptiveTransitionTests(unittest.TestCase):
 def asset(self,pose):return dict(points=[(0,pose)],frames=1,metadata=dict(minimum_core_ms=0))
 def test_small_medium_large_displacements(self):
  for delta,expected in ((.1,.5),(.76,.76),(1.4,1.)):
   self.assertEqual(adaptive_transition([0,0],self.asset([delta,0])),expected)
 def test_each_connection_uses_its_own_previous_exit(self):
  a=self.asset([.9,0]);self.assertEqual(adaptive_transition([0,0],a),.9);self.assertEqual(adaptive_transition([.8,0],a),.5)
 def test_manual_override_is_bounded(self):
  a=self.asset([1,0]);self.assertEqual(adaptive_transition([0,0],a,.65),.65)
  for v in (.49,1.01,float('nan'),True):
   with self.assertRaises(ValueError):adaptive_transition([0,0],a,v)
 def test_arrival_does_not_move_with_entry_duration(self):
  a=self.asset([0,0]);anchor={0:dict(start=3.)};keys=[dict(frame=0,unit=0)]
  for entry in (.5,.7,1.):
   r=compile_core(a,keys,anchor,0,False,entry);self.assertEqual(r['arrival_s'],3.);self.assertAlmostEqual(r['start_s'],3-entry)
 def test_resume_does_not_assume_the_interrupted_exit_pose(self):
  from GuideBot.actions.catalog import Catalog
  from GuideBot.task.guide.resume import remaining_gestures
  c=Catalog();p=dict(action='R_Center_Present',keyframes=[dict(frame=0,unit=0)],hold_s=0,transition_s=.5)
  seg=dict(text='甲乙',anchors=[dict(index=0,text='甲',text_offset=0,start=2.),dict(index=1,text='乙',text_offset=1,start=3.)],plans=[p])
  suffix=remaining_gestures(seg,1.,c);self.assertEqual(suffix['plans'][0]['transition_s'],1.);self.assertEqual(p['transition_s'],.5)
  seg['anchors'][0]['start']=1.7
  self.assertEqual(remaining_gestures(seg,1.,c)['plans'],[])
if __name__=='__main__':unittest.main()

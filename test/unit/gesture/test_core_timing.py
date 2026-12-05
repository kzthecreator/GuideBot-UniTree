"""Core-only timing: independent keyword spans and fixed preview phases."""
import os, unittest
from unittest.mock import patch
from GuideBot.gesture.core_timing import compile_core, preview_profile, minimum_core_ms
class CoreTimingTests(unittest.TestCase):
 def asset(self,n=4):return dict(frames=n,metadata=dict(minimum_core_ms=3000,nominal_duration_ms=3000))
 def test_nonuniform_independent_anchors(self):
  a=self.asset();r=compile_core(a,[dict(frame=0,unit=0),dict(frame=1,unit=1),dict(frame=3,unit=2)],{0:{'start':3},1:{'start':4},2:{'start':10}},0,False)
  self.assertEqual(r['frame_durations_s'],[1,3,3]);self.assertEqual(r['start_s'],2.5);self.assertEqual(r['end_s'],10);self.assertEqual(r['hold_s'],0)
 def test_unanchored_interpolation_and_total_floor(self):
  r=compile_core(self.asset(),[dict(frame=1,unit=0),dict(frame=2,unit=1)],{0:{'start':5},1:{'start':5.5}},0,False)
  self.assertAlmostEqual(sum(r['frame_durations_s']),3);self.assertAlmostEqual(r['arrival_s']+r['frame_durations_s'][0],5)
 def test_full_core_shorter_than_floor_rejected(self):
  with self.assertRaisesRegex(ValueError,'too_close'):compile_core(self.asset(),[dict(frame=0,unit=0),dict(frame=3,unit=1)],{0:{'start':2},1:{'start':3}},0,False)
 def test_preview_equal_ratios_and_fixed_phases(self):
  p=preview_profile(3000,4);self.assertEqual(p['minimum_total_ms'],3500);self.assertEqual(p['frame_weights'],[1,1,1]);self.assertEqual(p['phase_weights'],dict(transition=.5,core=3,hold=0))
 def test_single_frame(self):
  p=preview_profile(3000,1);self.assertEqual(p['minimum_total_ms'],500)
  a=self.asset(1);a['metadata']['minimum_core_ms']=0
  r=compile_core(a,[dict(frame=0,unit=0)],{0:{'start':4}},0,False);self.assertEqual(r['core_s'],0);self.assertEqual(r['hold_s'],0)
 def test_equal_preview_adapter_validates_for_native_protocol(self):
  from GuideBot.robot.motion.assets import validate_timing_profile
  for n in (1,2,3,6):
   p=preview_profile(3000,n);self.assertEqual(validate_timing_profile(p,n),p)
 def test_single_keyword_moves_exact_frame(self):
  r=compile_core(self.asset(),[dict(frame=2,unit=0)],{0:{'start':8}},0,False)
  self.assertEqual(r['frame_durations_s'],[1,1,1]);self.assertEqual(r['arrival_s']+sum(r['frame_durations_s'][:2]),8)
 def test_legacy_core_floor_conversion(self):
  self.assertEqual(minimum_core_ms(dict(timing_profile=dict(minimum_total_ms=4000,phase_weights=dict(transition=1,core=2,hold=1))),3),2000)
if __name__=='__main__':unittest.main()

"""Experimental frozen stop windows; no cloud, audio or hardware."""
import json
import unittest
from unittest.mock import patch
from test.unit.gesture.test_anchor_grace import AnchorGraceTests
from GuideBot.actions.semantic import instructions
from GuideBot.actions.timing import compile_intent
from runtime.app.workers.motion_executor import MotionExecutor, MotionTimingRejected

class OriginalEndTests(unittest.TestCase):
    def setUp(self):
        self.flag=patch.dict('os.environ',GUIDEBOT_GESTURE_EXPERIMENT='original-end');self.flag.start()
        self.helper=AnchorGraceTests();self.helper.catalog=__import__('GuideBot.actions.catalog',fromlist=['Catalog']).Catalog()
    def tearDown(self):self.flag.stop()
    def test_late_preserves_original_stop(self):
        s,now,events,job=self.helper.setup_reply()
        original=compile_intent(s.catalog.assets[job.plan.action],job.plan.parameters['keyframes'],s.replies['r'].anchors,0.,allow_negative_start=True)
        now[0]=100+original['end_s']-.25;s.tick()
        cmd=next(v for k,v in events if k=='gesture.command')
        self.assertAlmostEqual(cmd['end_monotonic'],100+original['end_s'])
        self.assertEqual(cmd['timing_mode'],'original_end_test')
        payload=MotionExecutor(s.catalog,clock=lambda:now[0]).sequence(cmd)
        self.assertNotIn('end_monotonic',payload) # cutoff owned by ROS motion node
        self.assertEqual(payload['序列']['steps'][0]['transition_ms'],700)
        now[0]=cmd['end_monotonic']
        with self.assertRaises(MotionTimingRejected):MotionExecutor(s.catalog,clock=lambda:now[0]).sequence(cmd)
    def test_expired_skips(self):
        s,now,events,job=self.helper.setup_reply();now[0]+=10;s.tick()
        self.assertEqual(job.reason,'original_end_expired')
        self.assertFalse(any(k=='gesture.command' for k,v in events))
    def test_filter_is_scoped(self):
        catalog=self.helper.catalog
        self.assertNotIn('B_Lateral_Beat',instructions(catalog))
        with patch.dict('os.environ',GUIDEBOT_GESTURE_EXPERIMENT=''):
            self.assertIn('B_Lateral_Beat',instructions(catalog))
    def test_motion_node_stops_at_original_end_even_when_still_playing(self):
        # Exercise the production execute method with a deterministic clock;
        # no rclpy import, DDS, SDK or native motion process.
        import ast
        from pathlib import Path
        from types import SimpleNamespace as NS
        from unittest.mock import MagicMock
        tree=ast.parse(Path('runtime/ros2/nodes/motion_node.py').read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef))
        fn=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='execute')
        clock=[100.];calls=[]
        def host(v):
            calls.append((clock[0],v['op']))
            if v['op']=='motion_status':return dict(state='playing',ownership='owned')
            return {}
        node=MagicMock();node.catalog.definitions={'R_Center_Present':{}}
        node.session_state.context_expiry=0;node.session_state.fence.session='s';node.session_state.fence.closed=set();node.session_state.host.side_effect=host
        goal=NS(action='R_Center_Present',job_id='j',response_id='r',session_id='s',generation=1,
                start_monotonic=100.,arrival_monotonic=101.,end_monotonic=100.25,
                scheduler_managed=False,timing_mode='original_end_test',core_s=0.,hold_s=0.,has_duration=False)
        handle=MagicMock();handle.request=goal;handle.is_cancel_requested=False
        def sleep(dt):clock[0]+=dt
        env=dict(time=NS(monotonic=lambda:clock[0],sleep=sleep),ExecuteGesture=NS(Result=lambda:NS(),Feedback=lambda **k:NS(**k)),
                 Catalog=NS(context_allows=lambda *a:True),message=lambda *a:None,MotionState=object)
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'<motion-node-test>','exec'),env)
        result=env['execute'](node,handle)
        stops=[t for t,op in calls if op=='stop_motion']
        self.assertEqual(len(stops),1);self.assertGreaterEqual(stops[0],goal.end_monotonic)
        self.assertLess(stops[0]-goal.end_monotonic,.006)
        self.assertTrue(result.success);self.assertEqual(result.outcome,'original_end_cutoff_stop_requested')

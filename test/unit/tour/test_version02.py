import ast
import importlib.util
import math
from pathlib import Path
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from GuideBot.tour.doubao import DoubaoTourSession

SCRIPTS = Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts'
spec = importlib.util.spec_from_file_location('arrival_latency_02', SCRIPTS/'arrival_latency_02.py')
policy = importlib.util.module_from_spec(spec); spec.loader.exec_module(policy)


class Version02Tests(unittest.TestCase):
    def samples(self):
        return [dict(ok=False,score=1.396,inliers=.873,unknown=.105,points=616,footprint_clear=True) for _ in range(3)]

    def test_recorded_p1_can_present_but_is_not_strictly_verified(self):
        q=self.samples()
        self.assertTrue(policy.presentation_station(q,.755,.85))
        self.assertFalse(policy.verified_station(q,.755,.85))
        self.assertFalse(policy.presentation_station(q,.9,.85))
        q[1]['footprint_clear']=False
        self.assertFalse(policy.presentation_station(q,.5,.85))
        q=self.samples();q[1]['unknown']=.2
        self.assertFalse(policy.presentation_station(q,.5,.85))
        q=self.samples();q[1]['inliers']=.8
        self.assertFalse(policy.presentation_station(q,.5,.85))
        self.assertFalse(policy.presentation_station(self.samples()[:2],.5,.85))

    def test_actual_arrival_starts_presentation_only_after_completed_turn(self):
        tree=ast.parse((SCRIPTS/'tour_integrated_02.py').read_text())
        fn=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='finish_station_after_turn')
        class Bind(ast.NodeTransformer):
            def visit_Nonlocal(self,node):return ast.copy_location(ast.Global(names=node.names),node)
        module=ast.Module(body=[Bind().visit(fn)],type_ignores=[])
        saved=[];state=dict(arrival_turn_status='completed')
        ns=dict(time=time,math=math,following=False,map_odom_pose=lambda:(0,0,0),
            arrival_checkpoint=Mock(),sample_arrival_geometry=self.samples,
            current_pose=lambda:(.5,0,0),arrive_radius=.85,state=state,
            save=lambda *a,**k:saved.append(k),presentation_station=policy.presentation_station,
            recover_geometry=Mock(side_effect=RuntimeError('strict recovery required')))
        exec(compile(ast.fix_missing_locations(module),'arrival02','exec'),ns)
        self.assertEqual(ns['finish_station_after_turn'](None,dict(x=0,y=0),1.,'audience_default'),(.5,1.,False))
        self.assertTrue(saved[-1]['localization_deferred'])
        self.assertFalse(saved[-1]['arrival_position_verified'])
        state['arrival_turn_status']='blocked'
        with self.assertRaisesRegex(RuntimeError,'strict recovery required'):
            ns['finish_station_after_turn'](None,dict(x=0,y=0),1.,'audience_default')

    def test_opening_detector_is_not_used_for_other_stations_or_answers(self):
        s=DoubaoTourSession.__new__(DoubaoTourSession)
        s.wake=Mock();s.opening_wake=Mock();s.opening_wake_active=False
        s.last_snapshot=dict(phase='NARRATING',interaction='LISTENING',point_id='point_0')
        s.tour=SimpleNamespace(points=[dict(id='point_0')])
        s._detect_wake(b'opening')
        s.opening_wake.detect.assert_called_once_with(b'opening');s.wake.detect.assert_not_called()
        s.last_snapshot['interaction']='ANSWERING';s._detect_wake(b'answer')
        s.wake.detect.assert_called_once_with(b'answer')
        s.last_snapshot.update(interaction='LISTENING',point_id='point_1');s._detect_wake(b'p2')
        self.assertEqual(s.opening_wake.detect.call_count,1)


if __name__=='__main__':unittest.main()

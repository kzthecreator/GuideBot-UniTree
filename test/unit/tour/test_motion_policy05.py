"""05 departure tolerance, speed ownership and refresh behavior without ROS/hardware."""
import ast
import math
from pathlib import Path
import sys
from types import SimpleNamespace as N
import unittest
from unittest.mock import Mock

SCRIPTS=Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts'
sys.path.insert(0,str(SCRIPTS))
from tour_motion05 import departure_quality,travel_velocity,should_refresh
from speed_limit05 import SessionSpeedLimit,reset_needed


def function(name,ns):
    source=SCRIPTS/'tour_integrated_05.py'
    tree=ast.parse(source.read_text())
    fn=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
    class Bind(ast.NodeTransformer):
        def visit_Nonlocal(self,node):return ast.copy_location(ast.Global(names=node.names),node)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[Bind().visit(fn)],type_ignores=[])),str(source),'exec'),ns)
    return ns[name]


class MotionPolicy05Tests(unittest.TestCase):
    def recorded(self):
        return dict(ok=False,reason='scan_map_mismatch',score=1.4019933554817277,
            inliers=.8787375415282392,unknown=.0664451827242525,points=602,footprint_clear=True)

    def test_recorded_unknown_only_mismatch_does_not_change_other_requirements(self):
        original=self.recorded();result=departure_quality(original)
        self.assertTrue(result['ok']);self.assertFalse(original['ok'])
        self.assertEqual(result['reason'],'departure_unknown_within_05_limit')
        for change in [dict(unknown=.081),dict(score=1.51),dict(inliers=.849),
                       dict(footprint_clear=False),dict(points=119),dict(score=float('nan'))]:
            self.assertFalse(departure_quality(dict(original,**change))['ok'],change)

    def test_actual_departure_samples_three_scans_and_accepts_without_relocalizing(self):
        clock=[0.];stamp=[0];saved=[]
        message=N(header=N(stamp=N(sec=0,nanosec=0)))
        def spin(*args,**kwargs):
            clock[0]+=.03;stamp[0]+=1;message.header.stamp.nanosec=stamp[0]
        ns=dict(following=True,deferred_costmap_refresh=[False],
            arrival_checkpoint=Mock(),time=N(monotonic=lambda:clock[0]),
            node=object(),rclpy=N(spin_once=spin),scan_map_quality=self.recorded,
            arrival_scan=dict(geometry_message=message),departure_quality=departure_quality,
            save=lambda *args,**fields:saved.append(fields),
            wait_for_departure_stop=Mock(),wait_for_verified_geometry=Mock(),
            crowd_pending=[None],crowd_transform=[None])
        run=function('verify_departure_geometry',ns)
        self.assertFalse(run());self.assertFalse(ns['following'])
        self.assertEqual(stamp[0],3)
        self.assertEqual(len(saved[-1]['departure_geometry_samples']),3)
        ns['wait_for_verified_geometry'].assert_not_called()
        ns['scan_map_quality']=lambda:dict(self.recorded(),unknown=.12)
        ns['wait_for_verified_geometry'].side_effect=RuntimeError('strict recovery')
        with self.assertRaisesRegex(RuntimeError,'strict recovery'):run()
        ns['wait_for_verified_geometry'].assert_called_once()

    def test_zero_or_stopped_commands_are_never_replaced_with_creeping(self):
        self.assertEqual(travel_velocity(0.,0.,0.),(0.,0.,0.))
        self.assertEqual(travel_velocity(0.,0.,.8),(0.,0.,.8))
        x,y,yaw=travel_velocity(.6,.8,.2)
        self.assertAlmostEqual(math.hypot(x,y),.4);self.assertEqual(yaw,.2)
        self.assertEqual(travel_velocity(-.2,0.,0.),(-.2,0.,0.))
        ns=dict(following=True,turn_control=dict(active=False),last_command=None,
                time=N(monotonic=lambda:1.),send=Mock(),travel_velocity=travel_velocity)
        send=function('velocity',ns)
        send(N(linear=N(x=0.,y=0.),angular=N(z=0.)))
        ns['send'].assert_called_once_with((0.,0.,0.))
        ns['turn_control']['active']=True
        send(N(linear=N(x=.8,y=0.),angular=N(z=0.)))
        self.assertEqual(ns['send'].call_count,1)

    def test_earlier_refresh_only_for_unblocked_stall_and_still_bounded(self):
        self.assertTrue(should_refresh(2.01,0.,False,0,0.,20.))
        self.assertFalse(should_refresh(2.01,2.01,True,0,0.,20.))
        self.assertTrue(should_refresh(9.,8.01,True,0,0.,20.))
        self.assertFalse(should_refresh(9.,0.,False,2,0.,20.))
        self.assertFalse(should_refresh(9.,0.,False,1,15.,20.))


class SpeedScope05Tests(unittest.TestCase):
    def setup_scope(self,subscribers=1):
        clock=[0.];values=[]
        publisher=Mock();publisher.get_subscription_count.return_value=subscribers
        publisher.publish.side_effect=lambda m:values.append((m.speed_limit,m.percentage))
        node=Mock();node.get_publishers_info_by_topic.return_value=[]
        node.create_publisher.return_value=publisher
        factory=lambda:N(header=N(stamp=None))
        scope=SessionSpeedLimit(node,message_factory=factory,clock=lambda:clock[0])
        return scope,node,clock,values

    def test_limit_updates_controller_and_cleanup_cannot_reapply_it(self):
        scope,node,clock,values=self.setup_scope()
        scope.start(lambda:None)
        self.assertEqual(values,[(.4,False)])
        clock[0]+=.6;scope.tick();self.assertEqual(len(values),2)
        def spin():clock[0]+=.6;scope.tick()
        scope.reset(spin)
        self.assertEqual(values[-3:],[(0.,False)]*3)
        self.assertFalse(scope.active)
        clock[0]+=2.;scope.tick();self.assertEqual(len(values),5)

    def test_no_controller_or_stop_prevents_limit_activation(self):
        scope,node,clock,values=self.setup_scope(0)
        def spin():clock[0]+=.5
        with self.assertRaisesRegex(RuntimeError,'subscriber unavailable'):scope.start(spin)
        self.assertFalse(scope.active);self.assertEqual(values,[])
        scope,node,clock,values=self.setup_scope()
        with self.assertRaisesRegex(RuntimeError,'operator stopped'):
            scope.start(lambda:None,stopped=lambda:True)
        self.assertFalse(scope.active);self.assertEqual(values,[])

    def test_other_publishers_and_other_sessions_are_not_overwritten(self):
        node=Mock();node.get_publishers_info_by_topic.return_value=[object()]
        with self.assertRaisesRegex(RuntimeError,'another speed-limit publisher'):
            SessionSpeedLimit(node,message_factory=Mock())
        node.create_publisher.assert_not_called()
        self.assertTrue(reset_needed(dict(run='mine',speed_limit05_active=True),'mine'))
        self.assertFalse(reset_needed(dict(run='other',speed_limit05_active=True),'mine'))
        self.assertFalse(reset_needed(dict(run='mine',speed_limit05_active=False),'mine'))

if __name__=='__main__':unittest.main()

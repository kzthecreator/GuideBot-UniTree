"""Exercise the actual restore method with ROS-shaped slotted message fields."""
import ast,math
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

SCRIPT=Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts/navigation_standby.py'

class Pose:
    __slots__=('position','orientation')
    def __init__(self):self.position=SimpleNamespace(x=0.,y=0.);self.orientation=SimpleNamespace(z=0.,w=1.)
class PoseWithCovariance:
    __slots__=('pose','covariance')
    def __init__(self):self.pose=Pose();self.covariance=[0.]*36
class Message:
    def __init__(self):self.header=SimpleNamespace(frame_id='',stamp=None);self.pose=PoseWithCovariance()

class RetainedPoseTests(unittest.TestCase):
    def test_saved_pose_is_published_once_with_covariance_in_correct_message_field(self):
        tree=ast.parse(SCRIPT.read_text());method=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='restore_pose')
        env=dict(PoseWithCovarianceStamped=Message,math=math,time=SimpleNamespace(monotonic=lambda:1.))
        exec(compile(ast.fix_missing_locations(ast.Module(body=[method],type_ignores=[])),str(SCRIPT),'exec'),env)
        stamp=SimpleNamespace(sec=100,nanosec=1)
        obj=SimpleNamespace(node=Mock(),initialpub=Mock(),stability=Mock(),wait=Mock(),fresh_snapshot=Mock(),resume_phase=nullcontext)
        obj.node.get_clock.return_value.now.return_value.to_msg.return_value=stamp
        env['restore_pose'](obj,dict(x=1,y=2,yaw=.3,covariance=[0.]*36))
        obj.initialpub.publish.assert_called_once();msg=obj.initialpub.publish.call_args.args[0]
        self.assertEqual(msg.header.frame_id,'map');self.assertEqual(msg.pose.pose.position.x,1)
        self.assertEqual(msg.pose.covariance[0],.04)
        self.assertGreater(msg.pose.covariance[35],0)
        self.assertEqual(obj.wait.call_count,2);obj.fresh_snapshot.assert_called_once()

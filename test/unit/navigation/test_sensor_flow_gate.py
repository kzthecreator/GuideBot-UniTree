import ast,json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock

SCRIPT=Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts/host_sensor_bridge.py'

class FlowGateTests(unittest.TestCase):
    def methods(self):
        tree=ast.parse(SCRIPT.read_text());names={'check_flow','forward','accept'}
        methods=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name in names]
        env=dict(json=json,TOPICS={k:('/'+k,object,0) for k in ['cloud','imu','body_odom','relocation_odom']},qos_profile_sensor_data=object())
        exec(compile(ast.fix_missing_locations(ast.Module(body=methods,type_ignores=[])),str(SCRIPT),'exec'),env)
        return env

    def test_constructor_does_not_overwrite_ros_readonly_subscriptions(self):
        class FoxyNode:
            def __init__(self,name):pass
            @property
            def subscriptions(self):return iter(())
            def create_timer(self,*args):pass
            def create_subscription(self,*args):return object()
        env=self.methods();env['Node']=FoxyNode
        tree=ast.parse(SCRIPT.read_text());relay=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Relay')
        exec(compile(ast.fix_missing_locations(ast.Module(body=[relay],type_ignores=[])),str(SCRIPT),'exec'),env)
        instance=env['Relay'](Mock())
        self.assertEqual(len(list(instance.subscriptions)),0)
        self.assertTrue(instance.enabled)
        self.assertEqual(len(instance.sensor_subscriptions),4)

    def test_fenced_pause_unsubscribes_and_resume_does_not_duplicate_subscribers(self):
        env=self.methods()
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'flow.json';client=Mock()
            obj=SimpleNamespace(flow_file=path,flow_token='ours',enabled=True,sensor_subscriptions={k:object() for k in env['TOPICS']},client=client,last={'cloud':1},destroy_subscription=Mock(),create_subscription=Mock(side_effect=lambda *a:object()),forward=Mock())
            path.write_text(json.dumps(dict(token='old',enabled=False)));env['check_flow'](obj)
            obj.destroy_subscription.assert_not_called()
            path.write_text(json.dumps(dict(token='ours',enabled=False)));env['check_flow'](obj)
            self.assertEqual(obj.destroy_subscription.call_count,4);client.close.assert_called_once()
            self.assertFalse(obj.enabled);self.assertIsNone(obj.client)
            path.write_text(json.dumps(dict(token='ours',enabled=True)));env['check_flow'](obj);env['check_flow'](obj)
            self.assertEqual(obj.create_subscription.call_count,4);self.assertEqual(obj.last,{})

    def test_already_queued_callbacks_cannot_send_while_disabled(self):
        env=self.methods();obj=SimpleNamespace(enabled=False,client=Mock(),server=Mock())
        env['forward'](obj,'cloud',0,object());env['accept'](obj)
        obj.client.sendall.assert_not_called();obj.server.accept.assert_not_called()

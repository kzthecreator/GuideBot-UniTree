"""Freshness limits and fail-closed diagnostics survive executor separation."""
import ast,importlib.util,json,math,threading
from pathlib import Path
from types import SimpleNamespace,MethodType
import unittest
from unittest.mock import Mock

SCRIPTS=Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts'
spec=importlib.util.spec_from_file_location('health_test_interlock',SCRIPTS/'motion_interlock.py')
interlock=importlib.util.module_from_spec(spec);spec.loader.exec_module(interlock)


def method(filename,name,env):
    tree=ast.parse((SCRIPTS/filename).read_text())
    found=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[found],type_ignores=[])),str(SCRIPTS/filename),'exec'),env)
    return env[name]


class HealthExecutorTests(unittest.TestCase):
    def health(self,tf_age=.01,monitor_error=None):
        class TFError(Exception):pass
        env=dict(time=SimpleNamespace(monotonic=lambda:100.,monotonic_ns=lambda:100000000000),
                 json=json,Time=lambda:None,TransformException=TFError,health_error=interlock.health_error)
        stamp=method('navigation_health.py','stamp',env)
        snapshot=method('navigation_health_turn09.py','snapshot',env)
        def transform(parent,child,*args):
            age=tf_age if (parent,child) in [('map','base_link'),('odom','base_link')] else -.3
            ns=round((100.-age)*1e9)
            return SimpleNamespace(header=SimpleNamespace(frame_id=parent,stamp=SimpleNamespace(sec=ns//10**9,nanosec=ns%10**9)))
        obj=SimpleNamespace(lock=threading.RLock(),node=SimpleNamespace(get_clock=lambda:SimpleNamespace(now=lambda:SimpleNamespace(nanoseconds=100000000000)),get_logger=lambda:Mock()),
            buffer=SimpleNamespace(lookup_transform=transform),stamps={k:99900000000 for k in ('odom_ns','scan_ns','localization_ns')},
            localization_ok=True,localization_details={},rejections={},monitor_error=monitor_error,
            thread=SimpleNamespace(is_alive=lambda:monitor_error is None),last_health_warning=-1e30,last_failure=None)
        obj.stamp=MethodType(stamp,obj)
        return obj,MethodType(snapshot,obj)

    def test_tf_over_half_second_still_rejected_and_edges_explain_it(self):
        obj,snapshot=self.health(tf_age=.511)
        values=snapshot()
        self.assertEqual(interlock.health_error(values,100.),'tf_ns_missing')
        self.assertAlmostEqual(obj.last_failure['tf_edges']['odom->base_link']['age_s'],.511)
        self.assertAlmostEqual(obj.last_failure['tf_edges']['map->odom']['age_s'],-.3)
        self.assertEqual(interlock.HEALTH_LIMITS['tf_ns'],.5)

    def test_executor_failure_does_not_reuse_fresh_previous_health(self):
        obj,snapshot=self.health(monitor_error='thread exited')
        values=snapshot()
        self.assertEqual(interlock.health_error(values,100.),'localization_unconfirmed')
        self.assertFalse(values['localization_ok']);self.assertNotIn('tf_ns',values)
        self.assertEqual(obj.last_failure['monitor_error'],'thread exited')

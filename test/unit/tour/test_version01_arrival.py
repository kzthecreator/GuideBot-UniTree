"""Verify stopped presentation and mandatory refresh before subsequent travel."""
import ast
import importlib.util
import math
from pathlib import Path
import time
import unittest
from unittest.mock import Mock

SCRIPTS = Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts'
spec = importlib.util.spec_from_file_location('arrival_latency_01', SCRIPTS/'arrival_latency_01.py')
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


def nested(name, namespace):
    tree = ast.parse((SCRIPTS/'tour_integrated_01.py').read_text())
    function = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
    class BindGlobals(ast.NodeTransformer):
        def visit_Nonlocal(self, node):
            return ast.copy_location(ast.Global(names=node.names), node)
    module = ast.Module(body=[BindGlobals().visit(function)], type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), str(SCRIPTS/'tour_integrated_01.py'), 'exec'), namespace)
    return namespace[name]


class Arrival01Tests(unittest.TestCase):
    def test_stationarity_rejects_recent_motion_stale_and_short_input(self):
        rows = [(i*.01, 0., 0., 0.) for i in range(141)]
        self.assertTrue(policy.stationary_window(rows, 1.41))
        self.assertFalse(policy.stationary_window(rows, 2.))
        self.assertFalse(policy.stationary_window(rows[-50:], 1.41))
        moved = list(rows); moved[-20] = (1.21, .03, 0., 0.)
        self.assertFalse(policy.stationary_window(moved, 1.41))
        invalid = list(rows); invalid[-1] = (1.4, float('nan'), 0., 0.)
        self.assertFalse(policy.stationary_window(invalid, 1.41))

    def test_no_shortcut_for_bad_geometry_or_outside_original_radius(self):
        samples = [dict(ok=True)]*3
        self.assertTrue(policy.verified_station(samples, .5, .85))
        self.assertFalse(policy.verified_station(samples, 1., .85))
        self.assertFalse(policy.verified_station(samples[:2], .5, .85))
        self.assertFalse(policy.verified_station(samples[:2]+[dict(ok=False)], .5, .85))

    def test_actual_recovery_defers_only_travel_costmaps_after_verified_station(self):
        samples = [dict(ok=True)]*3
        deferred = [False]
        events = []
        namespace = dict(time=time, math=math, following=False, send=Mock(), crowd_pending=[None],
            crowd_transform=[None], save=lambda *a, **k: events.append(k),
            Path=Path, status_path='/tmp/guidebot-01-unit/status.json',
            arrival_scan={}, grids={}, goal_handle=None,
            wait_for_departure_stop=Mock(), arrival_checkpoint=Mock(),
            sample_arrival_geometry=Mock(return_value=samples),
            current_pose=lambda: (.1,.1,0.), arrive_radius=.85,
            verified_station=policy.verified_station,
            deferred_costmap_refresh=deferred,
            clear_costmaps=Mock(side_effect=AssertionError('travel rebuild delayed narration')))
        fn = nested('recover_geometry', namespace)
        self.assertIsNone(fn(None, dict(x=0.,y=0.), 1))
        self.assertTrue(deferred[0])
        namespace['wait_for_departure_stop'].assert_called_once_with(stage='recovering',arrival=True)
        self.assertEqual(events[-1]['recovery'], 'geometry_confirmed_stationary_presentation')

    def test_actual_departure_refreshes_before_accepting_geometry(self):
        events = []; deferred = [True]; sample = iter(range(3))
        namespace = dict(following=True, arrival_checkpoint=lambda:events.append('stop'),
            deferred_costmap_refresh=deferred, save=Mock(),
            clear_costmaps=lambda:events.append('clear') or ['global:cleared','local:cleared'],
            wait_costmap_update=lambda **k:events.append('updated') or True,
            spin_until=lambda *a,**k:events.append('refilled') or True,
            time=time, rclpy=Mock(), node=None,
            scan_map_quality=lambda:events.append('geometry') or dict(ok=True),
            arrival_scan={})
        def spin(*args, **kwargs):
            stamp=next(sample)
            msg=Mock();msg.header.stamp.sec=1;msg.header.stamp.nanosec=stamp
            namespace['arrival_scan']['geometry_message']=msg
        namespace['rclpy'].spin_once.side_effect=spin
        self.assertFalse(nested('verify_departure_geometry',namespace)())
        self.assertFalse(deferred[0])
        self.assertLess(events.index('clear'),events.index('updated'))
        self.assertLess(events.index('updated'),events.index('refilled'))
        self.assertLess(events.index('refilled'),events.index('geometry'))


if __name__ == '__main__':
    unittest.main()

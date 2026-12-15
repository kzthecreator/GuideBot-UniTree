import ast
import copy
import importlib.util
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace


SCRIPTS = Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts'
with patch.object(sys, 'path', [str(SCRIPTS)]+sys.path):
    spec = importlib.util.spec_from_file_location('arrival_stability_tests', SCRIPTS/'arrival_stability.py')
    policy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(policy)


def stamp(at):
    return round((10.+at)*1e9)


class ParallelStabilityTests(unittest.TestCase):
    def sample(self, checker, at, x=0., yaw=0., pose_x=0., pose_yaw=0.):
        checker.observe_odom(stamp(at), at, x, 0., yaw)
        checker.observe_pose(stamp(at), at, pose_x, 0., pose_yaw)

    def test_windows_overlap_and_finish_at_half_second_not_point_eight(self):
        c = policy.ArrivalStability(stamp(0))
        for i in range(11):
            at = i*.05
            self.sample(c, at)
            result = c.status(at)
            self.assertEqual(result['odometry_stopped'], i >= 6)
            self.assertEqual(result['stable'], i == 10)
        self.assertEqual(c.status(.5)['stop_candidate_monotonic'], 0.)
        self.assertFalse(c.status(.7)['stable'], 'stale odometry must revoke arrival')

    def test_renewed_motion_resets_both_windows(self):
        c = policy.ArrivalStability(stamp(0))
        for i in range(9): self.sample(c, i*.05)
        self.sample(c, .45, x=.1)
        self.assertEqual(c.status(.45)['resets'], 1)
        for i in range(1,10):
            self.sample(c, .45+i*.05, x=.1)
            self.assertFalse(c.status(.45+i*.05)['stable'])
        self.sample(c, .95, x=.1)
        self.assertTrue(c.status(.95)['stable'])

    def test_slow_translation_and_rotation_cannot_accumulate_stable_evidence(self):
        for rotation in (False, True):
            c = policy.ArrivalStability(stamp(0))
            for i in range(30):
                self.sample(c, i*.05, x=0. if rotation else i*.005,
                            yaw=i*.01 if rotation else 0.)
                self.assertFalse(c.status(i*.05)['stable'])

    def test_sparse_duplicate_or_pre_scope_messages_do_not_prove_arrival(self):
        for kind in ('duplicate', 'sparse', 'old'):
            c = policy.ArrivalStability(stamp(0))
            for i in range(10):
                at = i*.2 if kind == 'sparse' else i*.1
                source = stamp(0) if kind == 'duplicate' else stamp(at)-int(20e9) if kind == 'old' else stamp(at)
                c.observe_odom(source, at, 0, 0, 0)
                c.observe_pose(source, at, 0, 0, 0)
                self.assertFalse(c.status(at)['stable'], kind)

    def test_amcl_jump_or_gap_requires_fresh_window(self):
        c = policy.ArrivalStability(stamp(0))
        for i in range(10): self.sample(c, i*.05)
        for i in range(10,20):
            self.sample(c, i*.05, pose_x=.1)
            self.assertFalse(c.status(i*.05)['stable'])
        self.sample(c, 1., pose_x=.1)
        self.assertTrue(c.status(1.)['stable'])
        # Odom is alive, but old AMCL samples cannot keep arrival valid.
        for i in range(21,33): c.observe_odom(stamp(i*.05), i*.05, 0, 0, 0)
        self.assertFalse(c.status(1.6)['stable'])

    def test_heading_wrap_does_not_reset_stationary_window(self):
        c = policy.ArrivalStability(stamp(0))
        for i in range(11):
            angle = math.pi+(-1)**i*.003
            self.sample(c, i*.05, yaw=angle, pose_yaw=angle)
        self.assertTrue(c.status(.5)['stable'])


class RunnerArrivalTests(unittest.TestCase):
    """Execute the actual nested handoff with synthetic sensor time, no ROS/SDK."""
    def run_arrival(self, *, distance=.5, heading=0., turn='completed', stable=True,
                    unhealthy=False):
        tree = ast.parse((SCRIPTS/'tour_integrated_05.py').read_text())
        function = copy.deepcopy(next(n for n in ast.walk(tree)
                                      if isinstance(n, ast.FunctionDef) and n.name == 'finish_station_after_turn'))
        function.body = [n for n in function.body if not isinstance(n, ast.Nonlocal)]
        pose_function = next(node for node in ast.walk(tree)
                             if isinstance(node, ast.FunctionDef) and node.name == 'current_pose')
        module = ast.fix_missing_locations(ast.Module(body=[pose_function, function], type_ignores=[]))
        clock = SimpleNamespace(now=0.)
        transform = SimpleNamespace(transform=SimpleNamespace(
            translation=SimpleNamespace(x=distance, y=0.),
            rotation=SimpleNamespace(x=0., y=0., z=math.sin(heading/2), w=math.cos(heading/2))))
        events, commands, leases = [], [], []
        checker_slot = [None]
        def spin(*args, **kw):
            clock.now = round(clock.now+.05, 3)
            if stable:
                c = checker_slot[0]
                c.observe_odom(stamp(clock.now), clock.now, 0, 0, 0)
                c.observe_pose(stamp(clock.now), clock.now, 0, 0, 0)
        class Lease:
            def __init__(self, *args, **kw): leases.append(kw)
            def __enter__(self): return self
            def __exit__(self, *args): pass
        def checkpoint():
            if unhealthy: raise RuntimeError('arrival telemetry unhealthy')
        namespace = dict(
            math=math, time=SimpleNamespace(monotonic=lambda: clock.now),
            node=SimpleNamespace(
                get_clock=lambda: SimpleNamespace(now=lambda: SimpleNamespace(nanoseconds=stamp(clock.now))),
                get_logger=lambda: SimpleNamespace(warning=lambda message: events.append(('warning', message)))),
            rclpy=SimpleNamespace(spin_once=spin), arrival_stability=checker_slot,
            save=lambda *args, **kw: events.append((args, kw)), send=commands.append,
            state={'arrival_turn_status': turn}, arrival_checkpoint=checkpoint,
            health=SimpleNamespace(buffer=SimpleNamespace(lookup_transform=lambda *args: transform)),
            Time=object, arrive_radius=.85,
            wrap=lambda value: math.atan2(math.sin(value), math.cos(value)),
            deferred_costmap_refresh=[False])
        exec(compile(module, str(SCRIPTS/'tour_integrated_05.py'), 'exec'), namespace)
        fake_confirmation = SimpleNamespace(ConfirmationLease=Lease)
        with patch.dict(sys.modules, {'arrival_stability': policy, 'localization_confirmation': fake_confirmation}):
            result = namespace['finish_station_after_turn'](None, {'x': 0., 'y': 0.}, 0., 'audience_default')
        return result, clock.now, events, commands, checker_slot

    def test_real_arrival_path_uses_parallel_evidence_without_geometry_search(self):
        result, elapsed, events, commands, checker = self.run_arrival()
        self.assertLess(elapsed, .7)
        self.assertEqual(result, (.5, 0., False))
        self.assertTrue(events[-1][1]['arrival_estimate_stable'])
        self.assertEqual(events[0][1]['arrival_geometry_required'], False)
        self.assertIsNone(checker[0])
        self.assertTrue(all(command == (0., 0., 0.) for command in commands))

    def test_distance_and_heading_outside_tolerance_allow_arrival(self):
        for distance, heading in [(.9, .1), (.5, .3), (.9, .3)]:
            with self.subTest(distance=distance, heading=heading):
                result, _, events, _, _ = self.run_arrival(distance=distance, heading=heading)
                self.assertEqual(result, (distance, 0., False))
                self.assertEqual(events[-2][0], 'warning')
                self.assertEqual(events[-1][1]['arrival_position_verified'], distance <= .85)
                self.assertAlmostEqual(events[-1][1]['arrival_yaw_error_rad'], -heading)

    def test_incomplete_turn_and_unhealthy_feedback_still_reject_arrival(self):
        for kwargs, reason in [({'turn': 'blocked'}, 'turn incomplete'),
                               ({'unhealthy': True}, 'telemetry unhealthy')]:
            with self.assertRaisesRegex(RuntimeError, reason): self.run_arrival(**kwargs)

    def test_missing_feedback_times_out_instead_of_accepting_station(self):
        with self.assertRaisesRegex(RuntimeError, 'within 30 seconds'):
            self.run_arrival(stable=False)

    def test_actual_sensor_callbacks_reject_stale_or_wrong_frame_evidence(self):
        tree = ast.parse((SCRIPTS/'tour_integrated_05.py').read_text())
        callbacks = [copy.deepcopy(n) for n in ast.walk(tree)
                     if isinstance(n, ast.FunctionDef) and n.name in ('odometry', 'arrival_pose')]
        module = ast.fix_missing_locations(ast.Module(body=callbacks, type_ignores=[]))
        c = policy.ArrivalStability(stamp(0))
        clock = SimpleNamespace(now=0.)
        env = dict(math=math, time=SimpleNamespace(monotonic=lambda: clock.now),
                   node=SimpleNamespace(get_clock=lambda: SimpleNamespace(
                       now=lambda: SimpleNamespace(nanoseconds=stamp(clock.now)))),
                   odom={}, odom_history=[], arrival_stability=[c])
        exec(compile(module, str(SCRIPTS/'tour_integrated_05.py'), 'exec'), env)
        def message(at, frame, child='base_link'):
            ns = stamp(at)
            pose = SimpleNamespace(position=SimpleNamespace(x=0., y=0.),
                                   orientation=SimpleNamespace(x=0., y=0., z=0., w=1.))
            return SimpleNamespace(header=SimpleNamespace(frame_id=frame, stamp=SimpleNamespace(
                sec=ns//10**9, nanosec=ns%10**9)), child_frame_id=child,
                pose=SimpleNamespace(pose=pose))
        for kind in ('stale', 'frame'):
            for i in range(11):
                clock.now = i*.05
                source = clock.now-1 if kind == 'stale' else clock.now
                env['odometry'](message(source, 'odom', 'wrong' if kind == 'frame' else 'base_link'))
                env['arrival_pose'](message(source, 'wrong' if kind == 'frame' else 'map'))
            self.assertFalse(c.status(clock.now)['stable'])
        for i in range(11,22):
            clock.now = i*.05
            env['odometry'](message(clock.now, 'odom'))
            env['arrival_pose'](message(clock.now, 'map'))
        self.assertTrue(c.status(clock.now)['stable'])

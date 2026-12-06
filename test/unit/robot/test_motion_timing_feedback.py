"""Current timing rejection survives the host boundary, without hardware/API."""
import json
import unittest
from types import SimpleNamespace
from GuideBot.gesture.catalog import Catalog, make_input
from test.archive.anchor_planner.prompts import messages
from GuideBot.gesture.scheduler import Scheduler
from GuideBot.gesture.core_timing import REALTIME_TRANSITION_S
from runtime.ipc.transport import ROSGestureService
from runtime.app.workers.motion_executor import MotionExecutor


class TimingFeedbackTests(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog()

    def test_real_failed_window_preserves_specific_reason_across_host_boundary(self):
        host = ROSGestureService.__new__(ROSGestureService)
        host.session_id, host.generation, host.mode = 'test', 1, 'simulation'
        host.running = True
        host.failed = SimpleNamespace(is_set=lambda:False)
        host.executor = MotionExecutor(self.catalog, clock=lambda:1993.828887712)
        now = 1993.828887712
        timing = self.catalog.execution_timing('L_Front_Hold')
        remaining = timing['minimum_execution_s'] - .05
        result = host._host(dict(session_id='test', generation=1, op='execute', event=dict(
            action='L_Front_Hold', job_id='long:0', start_monotonic=now,
            arrival_monotonic=now+REALTIME_TRANSITION_S, end_monotonic=now+remaining)))
        self.assertFalse(result['accepted'])
        self.assertEqual(result['reason'], 'insufficient_remaining_time')
        self.assertAlmostEqual(result['remaining_s'], remaining)
        self.assertAlmostEqual(result['minimum_required_s'], timing['minimum_execution_s'])

    def test_fixed_prompt_exposes_real_budget_and_failure_status(self):
        rows = []
        scheduler = Scheduler(self.catalog, lambda kind, **event:rows.append(event),
                              clock=lambda:100., immediate=True)
        scheduler.text('r', '请稍等。')
        scheduler.playback('r', 100.)
        plan = self.catalog.validate(dict(action='L_Front_Hold', start_unit=0, arrival_unit=1,
                                          start_s=0., end_s=3.), [0, 1], [])
        scheduler.add('r', plan, scheduler.replies['r'].units)
        scheduler.tick()
        scheduler.execution_result('r:0', False, 'insufficient_remaining_time')
        history = scheduler.planning_history('r')
        self.assertEqual(history[0]['status'], 'skipped')
        self.assertEqual(history[0]['reason'], 'insufficient_remaining_time')
        payload = dict(make_input('r', '请稍等。', existing=history), timing_contract='fixed_deadline')
        prompt = messages(self.catalog, payload)
        self.assertIn('minimum_remaining_s', prompt[0]['content'])
        self.assertIn('insufficient_remaining_time', prompt[-1]['content'])
        self.assertEqual(self.catalog.execution_timing('L_Front_Hold')['minimum_remaining_s'], REALTIME_TRANSITION_S)
        timing = self.catalog.execution_timing('L_Front_Hold')
        self.assertAlmostEqual(timing['minimum_execution_s'], timing['recorded_core_s'] + REALTIME_TRANSITION_S + timing['reserved_overhead_s'])

    def test_all_actions_use_current_transition_without_retiming_recorded_motion(self):
        for action in self.catalog.actions:
            timing = self.catalog.execution_timing(action)
            self.assertEqual(timing['minimum_remaining_s'], REALTIME_TRANSITION_S)
            self.assertGreaterEqual(timing['minimum_execution_s'],
                                    timing['recorded_core_s']+timing['minimum_transition_s'])

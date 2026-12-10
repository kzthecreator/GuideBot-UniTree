import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('navigation_sensor_clock',Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts/sensor_clock.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class ClockRecoveryTests(unittest.TestCase):
    def ready(self):
        c=module.FixedSensorClock()
        for i in range(61):c.observe(100+i*.02,688+i*.02)
        self.assertIsNotNone(c.offset)
        return c

    def test_transient_jump_requires_stable_window_then_recovers(self):
        c=self.ready();original=c.offset
        c.observe(101.5,689.22)
        self.assertIsNotNone(c.fault)
        self.assertIsNone(c.correct(101.22,689.22))
        for i in range(61):c.observe(101.52+i*.02,689.52+i*.02)
        self.assertIsNone(c.fault)
        self.assertEqual(c.recoveries,1)
        self.assertLessEqual(c.offset,original)
        self.assertIsNotNone(c.correct(102.72,690.72))

    def test_old_backlog_cannot_be_restamped_to_now(self):
        c=self.ready();offset=c.offset
        c.fault='clock_discontinuity'
        for i in range(150):c.observe(101.22+i*.02,700+i*.02)
        self.assertIsNotNone(c.fault)
        self.assertEqual(c.offset,offset)
        self.assertIsNone(c.correct(104.2,703))

    def test_future_and_excessive_shift_do_not_recover(self):
        c=self.ready();c.fault='clock_discontinuity'
        for i in range(100):c.observe(120+i*.02,690+i*.02)
        self.assertIsNotNone(c.fault)

    def test_noisy_window_restarts_recovery(self):
        c=self.ready();c.fault='clock_discontinuity'
        for i in range(15):c.observe(102+i*.02,690+i*.02)
        self.assertIsNotNone(c.fault)
        c.observe(102.6,690.3)
        for i in range(20):c.observe(103+i*.02,691+i*.02)
        self.assertIsNotNone(c.fault)

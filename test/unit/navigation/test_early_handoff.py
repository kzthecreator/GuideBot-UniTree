"""Worker done releases control, while slow process cleanup stays asynchronous."""
import ast
import importlib.util
import json
import math
import os
from pathlib import Path
import socket
import stat
import tempfile
import threading
import time
from types import MethodType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from GuideBot.navigation.nav2_05 import IntegratedNavigator
from GuideBot.navigation.navigator import Navigator


SCRIPTS = Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts'
spec = importlib.util.spec_from_file_location('bridge_handoff_tests', SCRIPTS/'bridge_handoff.py')
handoff = importlib.util.module_from_spec(spec)
spec.loader.exec_module(handoff)


class BridgeHandoffTests(unittest.TestCase):
    def bridge(self, folder):
        methods = [node for node in ast.walk(ast.parse((SCRIPTS/'host_velocity_bridge_turn4.py').read_text()))
                   if isinstance(node, ast.FunctionDef) and node.name in
                   ('handoff', 'tick', 'send_velocity', 'shutdown_outputs', 'response')]
        env = dict(time=time, json=json, os=os, stat=stat, math=math,
                   worker_done=handoff.worker_done, publish_handoff=handoff.publish_handoff,
                   rclpy=SimpleNamespace(ok=lambda: True, spin_once=Mock()))
        exec(compile(ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[])),
                     str(SCRIPTS/'host_velocity_bridge_turn4.py'), 'exec'), env)
        args = SimpleNamespace(handoff_file=str(folder/'handoff.json'),
                               mission_status=str(folder/'status.json'), run_tag='new',
                               enable_file=str(folder/'enable'), live=True)
        bridge = SimpleNamespace(args=args, quiesced=False, owned=True, pending={1: 'old'},
                                 last_output=(0., 0., 0.), request=Mock(), event=Mock(),
                                 policy=SimpleNamespace(fault=None, output=lambda now: (0., 0., 0.)),
                                 sock=Mock(), interlock=Mock(), counts={'accepted': 0, 'rejected': 0},
                                 enable_token='token')
        bridge.sock.recv.side_effect = BlockingIOError
        for name in ('handoff', 'tick', 'send_velocity', 'shutdown_outputs', 'response'):
            setattr(bridge, name, MethodType(env[name], bridge))
        return bridge

    def test_done_latches_silence_including_future_ticks_and_finally(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); bridge = self.bridge(root)
            (root/'status.json').write_text(json.dumps(dict(run='new', stage='done', speed_limit05_active=False)))
            bridge.tick()
            self.assertTrue(bridge.quiesced)
            self.assertTrue(json.loads((root/'handoff.json').read_text())['quiesced'])
            (root/'status.json').write_text(json.dumps(dict(run='another', stage='navigating')))
            for _ in range(5): bridge.tick()
            bridge.send_velocity((.8, 0, 0)); bridge.shutdown_outputs(); bridge.response(object())
            bridge.request.assert_not_called()
            bridge.interlock.check.assert_not_called()
            self.assertFalse(bridge.owned)
            self.assertEqual(bridge.pending, {})
            bridge.event.assert_called_once()

    def test_wrong_run_unfinished_failed_or_still_armed_never_releases(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); bridge = self.bridge(root)
            for fields in [dict(run='old', stage='done'), dict(run='new', stage='finishing'),
                           dict(run='new', stage='done', error='failed'),
                           dict(run='new', stage='done', speed_limit05_active=True),
                           dict(run='new', stage='done', speed_limit05_restore_error='error')]:
                (root/'status.json').write_text(json.dumps(fields))
                self.assertFalse(bridge.handoff(False))
            (root/'status.json').write_text(json.dumps(dict(run='new', stage='done')))
            self.assertFalse(bridge.handoff(True))
            bridge.policy.fault = 'api_timeout'
            self.assertFalse(bridge.handoff(False))
            self.assertFalse((root/'handoff.json').exists())


class DriverHandoffTests(unittest.TestCase):
    def test_control_receipt_releases_waiter_before_process_exit(self):
        with tempfile.TemporaryDirectory() as folder:
            driver = IntegratedNavigator(dict(stations=[], navigation_root=folder), Mock(), folder)
            driver.finishing = True
            driver.process = Mock(); driver.process.poll.return_value = None
            done = dict(run=driver.run, stage='done')
            receipt = dict(run=driver.run, quiesced=True, worker_done=True)
            with patch('GuideBot.navigation.nav2_05.read_json', side_effect=[done, receipt]): driver.poll()
            self.assertTrue(driver.handoff_event.is_set())
            self.assertFalse(driver.stop_event.is_set())
            driver.emit.assert_called_once_with('navigation_control_released')
            driver.finish = Mock()
            driver.finish_and_wait(timeout=.01)
            driver.thread = Mock(); driver.thread.is_alive.return_value = False
            driver.process.poll.return_value = 0
            driver.wait_cleanup()

    def test_old_receipt_does_not_allow_handoff(self):
        driver = IntegratedNavigator(dict(stations=[]), Mock(), '.')
        driver.finishing = True; driver.process = Mock(); driver.process.poll.return_value = None
        with patch('GuideBot.navigation.nav2_05.read_json', side_effect=[
                dict(run=driver.run, stage='done'), dict(run='old', quiesced=True, worker_done=True)]):
            driver.poll()
        self.assertFalse(driver.handoff_event.is_set())

    def test_background_failure_is_not_hidden(self):
        driver = IntegratedNavigator(dict(stations=[]), Mock(), '.')
        driver.thread = Mock(); driver.thread.is_alive.return_value = False
        driver.process = Mock(); driver.process.poll.return_value = 2
        driver.cancel = Mock()
        with self.assertRaisesRegex(RuntimeError, 'background cleanup failed'): driver.wait_cleanup()


class BackgroundCleanupTests(unittest.TestCase):
    def navigator(self, folder):
        return Navigator(dict(map_id='m', waypoints={'point1': dict(x=0, y=0, yaw=0, audience_yaw=0)}),
                         folder, threading.Event(), task=1, lifecycle=Mock())

    def test_retirement_does_not_wait_but_next_run_drains_old_cleanup(self):
        with tempfile.TemporaryDirectory() as folder:
            nav = self.navigator(folder); cleanup_started = threading.Event(); release = threading.Event()
            route = Path(folder)/'route.json'; route.write_text('{}')
            def cleanup(): cleanup_started.set(); release.wait(2)
            driver = SimpleNamespace(run='old', wait_cleanup=cleanup)
            nav._retire(driver, route)
            self.assertTrue(cleanup_started.wait(1)); self.assertTrue(route.exists())
            drained = threading.Event()
            thread = threading.Thread(target=lambda: (nav._drain_retired(), drained.set()))
            thread.start()
            self.assertFalse(drained.wait(.02))
            release.set(); thread.join(2)
            self.assertTrue(drained.is_set()); self.assertFalse(route.exists())

    def test_cleanup_failure_stops_future_work_and_surfaces_at_join(self):
        with tempfile.TemporaryDirectory() as folder:
            nav = self.navigator(folder)
            driver = SimpleNamespace(run='old', wait_cleanup=Mock(side_effect=RuntimeError('cleanup broken')))
            nav._retire(driver, None)
            with self.assertRaisesRegex(RuntimeError, 'cleanup broken'): nav._drain_retired()
            self.assertTrue(nav.stopping.is_set())

    def test_formal_navigation_resumes_audio_while_old_process_is_still_cleaning(self):
        cleanup_release = threading.Event(); cleaning = threading.Event(); audio = threading.Event()
        class Driver:
            run = 'old'
            def __init__(self, config, emit, directory): self.emit = emit
            def go_to(self, point, token): self.emit('arrived', point_id=point, task_id=token)
            def finish_and_wait(self): pass
            def wait_cleanup(self): cleaning.set(); cleanup_release.wait(2)
            def cancel_and_wait(self): raise AssertionError('successful handoff must not cancel or join cleanup')
        with tempfile.TemporaryDirectory() as folder, \
                patch('GuideBot.navigation.nav2_05.NAV', Path(folder)), \
                patch('GuideBot.navigation.nav2_05.IntegratedNavigator', Driver):
            nav = self.navigator(folder); nav.after_move = audio.set
            try:
                nav.navigate('point1')
                self.assertTrue(audio.is_set())
                self.assertTrue(cleaning.wait(1))
                self.assertFalse(cleanup_release.is_set())
                self.assertTrue(nav.retired[0]['thread'].is_alive())
            finally:
                cleanup_release.set(); nav.close()

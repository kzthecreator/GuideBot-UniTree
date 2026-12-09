"""Browser monitor ownership, stale-state rejection and no navigation startup."""
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from GuideBot.navigation import browser_monitor as monitor


class BrowserMonitorTests(unittest.TestCase):
    def test_private_state_is_not_accepted_without_live_owned_worker(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder);desktop=base/'desktop-one';desktop.mkdir()
            (base/'current').symlink_to(desktop)
            (desktop/'status.json').write_text(json.dumps(dict(pid=123,state='running')))
            with patch.object(monitor,'BASE',base),patch.object(monitor,'worker_alive',return_value=False):
                self.assertIsNone(monitor.current())
            with patch.object(monitor,'BASE',base),patch.object(monitor,'worker_alive',return_value=True):
                self.assertEqual(monitor.current()[1]['pid'],123)

    def test_current_rejects_directory_outside_private_state_root(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)/'state';base.mkdir()
            outside=Path(folder)/'elsewhere';outside.mkdir()
            (base/'current').symlink_to(outside)
            with patch.object(monitor,'BASE',base):self.assertIsNone(monitor.current())

    def test_running_browser_does_not_publish_or_start_navigation(self):
        state=dict(pid=123,state='running',viewer='guidebot-browser-rviz-test')
        with patch.object(monitor,'current',return_value=(Path('/private/desktop'),state)), \
             patch.object(monitor.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='true\n')) as inspect, \
             patch('builtins.print'):
            self.assertEqual(monitor.require_browser_if_running(),state)
        self.assertEqual(inspect.call_args.args[0][:2],['docker','inspect'])

    def test_dead_viewer_cannot_pass_main_prerequisite(self):
        state=dict(viewer='stopped')
        with patch.object(monitor,'current',return_value=(Path('/private/desktop'),state)), \
             patch.object(monitor.subprocess,'run',return_value=SimpleNamespace(returncode=1,stdout='')):
            with self.assertRaisesRegex(RuntimeError,'进程已结束'):monitor.require_browser_if_running()

    def test_start_requires_manual_stack_before_creating_desktop(self):
        with patch('GuideBot.navigation.assets.load_navigation',return_value=dict(map_id='m')), \
             patch('GuideBot.navigation.stack.require_navigation',side_effect=RuntimeError('start stack manually')) as require, \
             patch.object(monitor.subprocess,'Popen') as launch:
            with self.assertRaisesRegex(RuntimeError,'manually'):monitor.start(6080)
        require.assert_called_once_with('m');launch.assert_not_called()

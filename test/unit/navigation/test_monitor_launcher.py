"""One-click preparation and macOS shell flow with fake SSH/browser executables."""
from contextlib import nullcontext,redirect_stdout
import importlib
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch

prepare=importlib.import_module('tools.navigation.prepare_monitor')
CLIENT=prepare.REPO/'tools/navigation/clients/Open-GuideBot-Monitor.command'


class PrepareMonitorTests(unittest.TestCase):
    def setUp(self):
        cleanup=patch.object(prepare,'cleanup_viewers')
        self.cleanup=cleanup.start();self.addCleanup(cleanup.stop)
        # Unit fixtures must not depend on another user's real main.py lock.
        active=patch('GuideBot.navigation.lifecycle.competition_active',return_value=False)
        active.start();self.addCleanup(active.stop)

    def test_active_competition_cannot_be_disturbed_by_monitor_launcher(self):
        with patch('GuideBot.navigation.lifecycle.competition_active',return_value=True), \
             patch.object(prepare,'container_running') as inspect,patch.object(prepare.browser,'start') as start:
            with self.assertRaisesRegex(RuntimeError,'正式任务运行中'):prepare.prepare(watch=True)
        inspect.assert_not_called();start.assert_not_called()
    def test_watch_other_checkout_reuses_shared_monitor_without_starting_stack(self):
        shared=dict(port=6081,url='http://127.0.0.1:6081/vnc.html?autoconnect=1')
        with patch.object(prepare,'container_running',return_value=True), \
             patch.object(prepare.subprocess,'run',return_value=SimpleNamespace(stdout='String value is: /work/maps/other_map.yaml')), \
             patch.object(prepare,'require_navigation') as require, \
             patch.object(prepare.browser,'current',return_value=None), \
             patch.object(prepare,'shared_monitor',return_value=shared), \
             patch.object(prepare,'assert_same_checkout') as same, \
             patch.object(prepare.browser,'start') as start, \
             patch.object(prepare.subprocess,'Popen') as spawn:
            self.assertEqual(prepare.prepare(watch=True),shared)
        require.assert_called_once_with('other_map')
        same.assert_not_called();start.assert_not_called();spawn.assert_not_called()

    def test_watch_existing_without_viewer_creates_only_monitor_for_actual_map(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'url').write_text('http://127.0.0.1:6080/vnc.html?autoconnect=1')
            with patch.object(prepare.subprocess,'run',return_value=SimpleNamespace(stdout='/work/maps/other_map.yaml')), \
                 patch.object(prepare,'require_navigation'), \
                 patch.object(prepare.browser,'current',side_effect=[None,(root,dict(port=6080))]), \
                 patch.object(prepare,'shared_monitor',return_value=None), \
                 patch.object(prepare.browser,'start') as start:
                self.assertEqual(prepare.watch_existing(6080)['port'],6080)
            start.assert_called_once_with(6080,map_id='other_map')

    def test_existing_correct_stack_and_monitor_are_reused_without_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder);(directory/'url').write_text('http://127.0.0.1:6080/vnc.html?autoconnect=1#password=test-secret')
            with patch.object(prepare,'load_navigation',return_value={'map_id':'m'}), \
                 patch.object(prepare,'container_running',return_value=True), \
                 patch.object(prepare,'assert_same_checkout') as same, \
                 patch.object(prepare,'require_navigation') as require, \
                 patch.object(prepare,'tool_lock',return_value=nullcontext()), \
                 patch.object(prepare.browser,'current',return_value=(directory,{'port':6080})), \
                 patch.object(prepare.browser,'start') as browser, \
                 patch.object(prepare.subprocess,'Popen') as spawn:
                result=prepare.prepare()
            same.assert_called_once();require.assert_called_once_with('m');browser.assert_called_once_with(6080)
            spawn.assert_not_called();self.assertEqual(result['port'],6080)

    def test_wrong_checkout_is_rejected_not_stopped(self):
        data=[dict(Mounts=[{'Destination':'/work/scripts','Source':'/someone-else/repo/scripts'}])]
        with patch.object(prepare.subprocess,'run',return_value=SimpleNamespace(stdout=json.dumps(data))):
            with self.assertRaisesRegex(RuntimeError,'不会停止或替换'):prepare.assert_same_checkout()

    def test_new_stack_is_started_only_by_explicit_preparation(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);deps=root/'deps';(deps/'usr/bin').mkdir(parents=True)
            for name in ('Xvfb','x11vnc','fluxbox'):(deps/'usr/bin'/name).touch()
            (root/'url').write_text('http://127.0.0.1:6081/vnc.html?autoconnect=1#password=test-secret')
            process=Mock();process.poll.return_value=None
            with patch.object(prepare,'load_navigation',return_value={'map_id':'m'}), \
                 patch.object(prepare,'STATE',root),patch.object(prepare.browser,'DEPS',deps), \
                 patch.object(prepare,'container_running',side_effect=[False,False,True]), \
                 patch.object(prepare,'require_navigation'),patch.object(prepare,'assert_same_checkout'),patch.object(prepare,'tool_lock',return_value=nullcontext()), \
                 patch.object(prepare.browser,'current',side_effect=[None,(root,{'port':6081})]), \
                 patch.object(prepare.browser,'start') as browser,patch.object(prepare.getpass,'getuser',return_value='kwx'), \
                 patch.object(prepare.subprocess,'Popen',return_value=process) as spawn,patch.object(prepare.time,'sleep'):
                self.assertEqual(prepare.prepare()['port'],6081)
            self.assertEqual(spawn.call_args.args[0][-2:],['start','m'])
            self.assertTrue(spawn.call_args.kwargs['start_new_session']);browser.assert_called_once_with(6081)

    def test_default_console_does_not_print_private_url(self):
        output=io.StringIO()
        with patch.object(prepare,'prepare',return_value=dict(port=6080,url='http://127.0.0.1:6080/#password=do-not-print')),redirect_stdout(output):
            prepare.main([])
        self.assertNotIn('do-not-print',output.getvalue())


class ViewerCleanupTests(unittest.TestCase):
    def test_cleanup_keeps_selected_viewer_and_never_stops_navigation(self):
        rows=[dict(Name='/guidebot-browser-rviz-1002-current',Config=dict(Labels={'guidebot.rviz.port':'6080'},Cmd=['rviz2'])),
              dict(Name='/guidebot-browser-rviz-1001-old',Config=dict(Labels={},Cmd=['rviz2'])),
              dict(Name='/guidebot-rviz-1002-_1001',Config=dict(Cmd=['exec rviz2']))]
        listing='guidebot-nav-guard\nguidebot-browser-rviz-1002-current\nguidebot-browser-rviz-1001-old\nguidebot-rviz-1002-_1001\nunrelated\n'
        with patch.object(prepare.browser,'current',return_value=None), \
             patch.object(prepare.subprocess,'run',side_effect=[SimpleNamespace(stdout=listing),SimpleNamespace(stdout=json.dumps(rows)),SimpleNamespace(),SimpleNamespace()]) as run:
            prepare.cleanup_viewers(6080)
        stops=[c.args[0] for c in run.call_args_list if c.args[0][:2]==['docker','stop']]
        self.assertEqual([c[-1] for c in stops],['guidebot-browser-rviz-1001-old','guidebot-rviz-1002-_1001'])

    def test_no_verified_keeper_means_no_cleanup(self):
        with patch.object(prepare.browser,'current',return_value=None), \
             patch.object(prepare.subprocess,'run',side_effect=[SimpleNamespace(stdout='guidebot-rviz-1002-old'),SimpleNamespace(stdout='[{"Name":"/guidebot-rviz-1002-old","Config":{"Cmd":["rviz2"]}}]')]) as run:
            with self.assertRaisesRegex(RuntimeError,'未清理'):prepare.cleanup_viewers(6080)
        self.assertEqual(run.call_count,2)


class MacLauncherTests(unittest.TestCase):
    def fake_tools(self,root):
        tools=root/'bin';tools.mkdir()
        shared='''import os,sys,json
from pathlib import Path
root=Path(os.environ['MONITOR_TEST_DIR'])
args=sys.argv[1:]
'''
        scripts={
            'ssh':shared+'''
if '-O' in args:
 action=args[args.index('-O')+1]
 if action=='check':raise SystemExit(0 if (root/'master').exists() else 1)
 if action=='forward':
  with (root/'forwards').open('a') as f:f.write(args[args.index('-L')+1]+'\\n')
  (root/'listening').touch();raise SystemExit(0)
if '-M' in args:(root/'master').touch();raise SystemExit(0)
(root/'remote.json').write_text(json.dumps({'command':args[-1],'script':sys.stdin.read()}))
if os.environ.get('MONITOR_TEST_PREPARE_FAIL'):raise SystemExit(2)
print('GUIDEBOT_PORT=6081')
print('GUIDEBOT_URL=http://127.0.0.1:6081/vnc.html?autoconnect=1#password=test-private')
''',
            'nc':shared+"raise SystemExit(0 if (root/'listening').exists() and args[-1]=='6081' else 1)\n",
            'open':shared+"(root/'opened').write_text(args[0])\n",
        }
        for name,body in scripts.items():
            p=tools/name;p.write_text('#!'+sys.executable+'\n'+body);p.chmod(0o755)
        return dict(os.environ,PATH=str(tools)+os.pathsep+os.environ['PATH'],
                    MONITOR_TEST_DIR=str(root),GUIDEBOT_MONITOR_CLIENT_STATE=str(root/'state'))

    def test_standalone_mac_opens_browser_and_reuses_its_tunnel(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);env=self.fake_tools(root)
            repository="Robot's project;$(do-not-execute)"
            for _ in range(2):
                result=subprocess.run(['bash',str(CLIENT),'--repo',repository],env=env,text=True,capture_output=True,timeout=10)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertNotIn('test-private',result.stdout+result.stderr)
            remote=json.loads((root/'remote.json').read_text())
            self.assertEqual(shlex.split(remote['command']),['bash','-s','--',repository,'0'])
            self.assertIn('prepare_monitor.py',remote['script'])
            syntax=subprocess.run(['bash','-n'],input=remote['script'],text=True,capture_output=True)
            self.assertEqual(syntax.returncode,0,syntax.stderr)
            self.assertEqual((root/'forwards').read_text().splitlines(),['127.0.0.1:6081:127.0.0.1:6081'])
            self.assertIn('#password=test-private',(root/'opened').read_text())

    def test_remote_failure_does_not_open_browser_or_forward_port(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);env=self.fake_tools(root);env['MONITOR_TEST_PREPARE_FAIL']='1'
            result=subprocess.run(['bash',str(CLIENT)],env=env,text=True,capture_output=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            self.assertFalse((root/'opened').exists());self.assertFalse((root/'forwards').exists())

    def test_long_home_state_keeps_socket_below_mac_limit_with_ssh_suffix(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);env=self.fake_tools(root)
            state=root/('long-macos-home-directory-' * 6)/'state'
            env['GUIDEBOT_MONITOR_CLIENT_STATE']=str(state)
            result=subprocess.run(['bash',str(CLIENT)],env=env,text=True,capture_output=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            control=(state/'unitree'/'control-path').read_text().strip()
            self.assertTrue(control.startswith('/tmp/gbm-'))
            self.assertLess(len((control+'.IpbAbNi5gx3WHjJy').encode()),104)
            self.assertEqual(Path(control).parent.stat().st_mode & 0o777,0o700)

    def test_heredoc_is_outside_command_substitution_for_macos_bash(self):
        source=CLIENT.read_text()
        self.assertIn('remote_prepare() {\nssh ',source)
        self.assertIn('REMOTE\n}\nresponse="$(remote_prepare)"',source)
        self.assertNotIn('response="$(ssh ',source)

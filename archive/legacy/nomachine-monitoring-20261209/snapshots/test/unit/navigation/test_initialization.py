"""Main's stack/desktop/pose bootstrap, without Docker, ROS or motion."""
import subprocess
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

from GuideBot.navigation import initialization as init
from GuideBot.navigation import stack


class InitializationTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        config=Path(folder.name)/'monitoring.json'
        config.write_text(json.dumps(dict(default='windows',users=dict(fk='mac',kwx='windows',lxy='windows'))))
        patch.object(init,'MONITOR_CONFIG',config).start()
        self.ready=patch.object(init,'wait_navigation_ready').start()
        patch.object(init,'install_monitor_shortcut').start()
        patch.object(init,'ssh_forwarded_environments',return_value=[]).start()
        self.render_error=patch.object(init,'rviz_render_error',return_value=None).start()
        patch.object(init,'RVIZ_WINDOW_SETTLE_S',0).start()
        self.addCleanup(patch.stopall)

    def test_default_points_and_explicit_overrides(self):
        for task, default in [(None,'point0'),(1,'point0'),(2,'point1'),(3,'point2')]:
            self.assertEqual(init.select_initial_point(task, lambda _:''), default)
            for value in '0123':
                self.assertEqual(init.select_initial_point(task, lambda _,v=value:v), 'point'+value)
            self.assertIsNone(init.select_initial_point(task, lambda _:' Y '))
        with patch('builtins.print'):
            self.assertEqual(init.select_initial_point(2, Mock(side_effect=['bad','1'])), 'point1')
        with self.assertRaisesRegex(RuntimeError,'交互'):
            init.select_initial_point(1, Mock(side_effect=EOFError))

    def config(self):
        return dict(map_id='m', reference_start_point0=dict(x=0,y=0,yaw=.1),
                    waypoints={f'point{i}':dict(x=i,y=-i,yaw=.2*i) for i in range(1,4)})

    def test_stack_then_rviz_then_pose_with_all_task_defaults(self):
        for task, point in [(None,'point0'),(1,'point0'),(2,'point1'),(3,'point2')]:
            events=[]
            with patch.object(init,'ensure_navigation',side_effect=lambda m:events.append(('stack',m))), \
                 patch.object(init,'ensure_rviz',side_effect=lambda:events.append(('rviz',))), \
                 patch('builtins.input',side_effect=lambda _:events.append(('prompt',)) or ''), \
                 patch.object(init,'run',side_effect=lambda argv,**kw:events.append(('pose',argv))),patch('builtins.print'):
                result=init.initialize_navigation(self.config(),task)
            self.assertEqual(result['point'],point)
            self.assertEqual([e[0] for e in events],['stack','rviz','prompt','pose'])
            argv=events[-1][1]
            self.assertIn('/work/scripts/initialize_task_pose.py',argv[5])
            self.assertEqual(float(argv[argv.index('--x')+1]),int(point[-1]))

    def test_manual_pose_is_not_overwritten(self):
        with patch.object(init,'ensure_navigation'),patch.object(init,'ensure_rviz'), \
             patch('builtins.input',return_value='y'),patch.object(init,'run') as publish, \
             patch.object(init,'read_pose',return_value=dict(x=8,y=9,yaw=1)) as read,patch('builtins.print'):
            result=init.initialize_navigation(self.config(),2)
        publish.assert_not_called();read.assert_called_once()
        self.assertIsNone(result['point']);self.assertEqual(result['pose']['x'],8)

    def test_missing_point_and_failed_feedback_require_reselection(self):
        config=self.config();config['waypoints'].pop('point3')
        with patch.object(init,'ensure_navigation'),patch.object(init,'ensure_rviz'), \
             patch('builtins.input',side_effect=['3','1','y']),patch('builtins.print'), \
             patch.object(init,'run',side_effect=subprocess.TimeoutExpired('pose',35)) as publish, \
             patch.object(init,'read_pose',return_value=dict(x=0,y=0,yaw=0)):
            result=init.initialize_navigation(config,1)
        publish.assert_called_once();self.assertIsNone(result['point'])

    def test_rviz_reuses_only_the_selected_desktop(self):
        with patch.object(init,'desktop_environment',return_value={'DISPLAY':':7'}), \
             patch.object(init,'rviz_window_visible',return_value=True) as visible, \
             patch.object(init.subprocess,'Popen') as start,patch('builtins.print'):
            init.ensure_rviz()
        visible.assert_called_once_with({'DISPLAY':':7'});start.assert_not_called()

    def test_rviz_does_not_report_success_for_a_failed_launcher(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(init,'STATE',Path(folder)), \
             patch.object(init,'wait_desktop',return_value={'DISPLAY':':7'}), \
             patch.object(init,'rviz_window_visible',return_value=False), \
             patch.object(init.subprocess,'Popen',return_value=Mock(poll=Mock(return_value=1))), \
             patch('builtins.print') as message:
            with self.assertRaisesRegex(RuntimeError,'未成功打开'):
                init.ensure_rviz()
        self.assertFalse(any('已确认RViz窗口' in str(call) for call in message.call_args_list))

    def test_rviz_requires_a_real_window_before_confirming_open(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(init,'STATE',Path(folder)), \
             patch.object(init,'wait_desktop',return_value={'DISPLAY':':7'}), \
             patch.object(init,'rviz_window_visible',side_effect=[False,False,True]) as visible, \
             patch.object(init.subprocess,'Popen',return_value=Mock(poll=Mock(return_value=None))), \
             patch.object(init.time,'sleep'),patch('builtins.print') as message:
            init.ensure_rviz()
        self.assertEqual(visible.call_count,3)
        self.assertTrue(any('已确认RViz窗口' in str(call) for call in message.call_args_list))

    def test_wrong_map_is_rejected_without_starting_another_container(self):
        with patch.object(stack,'container_running',return_value=True), \
             patch.object(stack,'run',return_value=SimpleNamespace(stdout='String value is: /work/maps/other.yaml')), \
             patch.object(stack.subprocess,'Popen') as start:
            with self.assertRaisesRegex(RuntimeError,'另一地图'):
                stack.ensure_navigation('m')
        start.assert_not_called()

    def test_reuse_waits_for_lifecycle_readiness(self):
        results=[SimpleNamespace(stdout='String value is: /work/maps/m.yaml'),
                 SimpleNamespace(stdout='inactive [2]\n'*2),
                 SimpleNamespace(stdout='String value is: /work/maps/m.yaml'),
                 SimpleNamespace(stdout='active [3]\n'*2)]
        with patch.object(stack,'container_running',return_value=True), \
             patch.object(stack,'run',side_effect=results) as run, \
             patch.object(stack.time,'sleep'),patch('builtins.print'):
            stack.ensure_navigation('m')
        self.assertEqual(run.call_count,4)

    def test_main_initializes_navigation_before_ros_runtime(self):
        from runtime.app.launcher import main
        with patch('GuideBot.task.runtime.preflight',return_value={'navigation':self.config()}), \
             patch('GuideBot.conversation.knowledge.load_environment'), \
             patch('GuideBot.conversation.providers.qwen.session.settings'), \
             patch.object(init,'initialize_navigation',return_value=dict(point='point2')) as initialize, \
             patch('runtime.app.launcher.LocalRuntime',side_effect=RuntimeError('runtime boundary')):
            with self.assertRaisesRegex(RuntimeError,'runtime boundary'):
                main(['--task','3','--no-motion','--voice-provider','qwen'])
        initialize.assert_called_once_with(self.config(),3)

    def test_check_does_not_start_stack_or_prompt_for_pose(self):
        from runtime.app.launcher import main
        with patch('GuideBot.task.runtime.preflight',return_value={'navigation':self.config()}), \
             patch.object(init,'initialize_navigation') as initialize,patch('builtins.input') as prompt, \
             patch('builtins.print'):
            self.assertEqual(main(['--task','2','--check']),0)
        initialize.assert_not_called();prompt.assert_not_called()

    def test_navigation_readiness_is_checked_after_pose(self):
        with patch.object(stack,'run',return_value=SimpleNamespace(stdout='active [3]\n'*3)),patch('builtins.print'):
            stack.wait_navigation_ready()

    def test_wait_for_user_desktop_login_then_continue(self):
        with patch.object(init,'desktop_environment',side_effect=[init.DesktopUnavailable('greeter'),{'DISPLAY':':0'}]), \
             patch.object(init.time,'sleep') as sleep,patch.object(init,'recover_desktop') as recover,patch('builtins.print') as message:
            self.assertEqual(init.wait_desktop(),{'DISPLAY':':0'})
        sleep.assert_not_called()
        recover.assert_called_once()
        self.assertIn('60秒',message.call_args.args[0])

    def test_desktop_wait_timeout_is_bounded_and_does_not_open_rviz(self):
        with patch.object(init,'desktop_environment',side_effect=init.DesktopUnavailable('greeter')), \
             patch.object(init.time,'monotonic',side_effect=[0,61]),patch.object(init,'recover_desktop') as recover, \
             patch.object(init.subprocess,'Popen') as start,patch('builtins.print'):
            with self.assertRaisesRegex(init.DesktopUnavailable,'桌面超时'):
                init.ensure_rviz()
        start.assert_not_called()

    def test_existing_desktop_never_restarts_nomachine(self):
        with patch.object(init,'desktop_environment',return_value={'DISPLAY':':1001'}), \
             patch.object(init,'recover_desktop') as recover:
            self.assertEqual(init.wait_desktop(),{'DISPLAY':':1001'})
        recover.assert_not_called()

    def test_recovery_failure_does_not_wait_or_continue(self):
        with patch.object(init,'desktop_environment',side_effect=init.DesktopUnavailable('no desktop')), \
             patch.object(init,'recover_desktop',side_effect=init.DesktopUnavailable('recovery failed')), \
             patch.object(init.time,'sleep') as sleep:
            with self.assertRaisesRegex(init.DesktopUnavailable,'recovery failed'):
                init.wait_desktop()
        sleep.assert_not_called()

    def test_monitoring_respects_per_user_configuration(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            config=Path(folder)/'monitoring.json'
            config.write_text(json.dumps(dict(default='windows',users=dict(fk='mac',kwx='windows',lxy='windows'))))
            with patch.object(init,'MONITOR_CONFIG',config):
                self.assertEqual(init.monitoring_mode('fk'),'mac')
                for user in ('kwx','lxy','new-user'):
                    self.assertEqual(init.monitoring_mode(user),'windows')

    def test_windows_rviz_never_discovers_or_recovers_nomachine(self):
        env={'DISPLAY':'localhost:10.0'}
        with patch.object(init,'monitoring_mode',return_value='windows'), \
             patch.object(init,'windows_environment',return_value=env), \
             patch.object(init,'wait_desktop',side_effect=AssertionError('NoMachine must not be used')), \
             patch.object(init,'recover_desktop',side_effect=AssertionError('NoMachine must not be restarted')), \
             patch.object(init,'rviz_window_visible',return_value=True),patch('builtins.print'):
            init.ensure_rviz()
        init.install_monitor_shortcut.assert_not_called()

    def test_windows_without_forwarding_fails_without_nomachine_fallback(self):
        with patch.object(init,'nav_environment',return_value={}), \
             patch.object(init,'desktop_environment') as desktop, \
             patch.object(init,'recover_desktop') as recover:
            with self.assertRaisesRegex(init.DesktopUnavailable,'ssh -X'):
                init.windows_environment()
        desktop.assert_not_called();recover.assert_not_called()

    def test_windows_uses_only_current_ssh_display(self):
        env={'DISPLAY':'localhost:12.0','XAUTHORITY':'/current/ssh/auth'}
        with patch.object(init,'nav_environment',return_value=env), \
             patch.object(init.subprocess,'run',return_value=SimpleNamespace(returncode=0)) as probe:
            self.assertEqual(init.windows_environment(),env)
        self.assertEqual(probe.call_args.kwargs['env']['DISPLAY'],'localhost:12.0')

    def test_non_fk_cannot_invoke_nomachine_recovery(self):
        with patch.object(init.pwd,'getpwuid',return_value=SimpleNamespace(pw_name='kwx')), \
             patch.object(init.subprocess,'run') as root:
            with self.assertRaisesRegex(init.DesktopUnavailable,'仅保留给fk'):
                init.recover_desktop()
        root.assert_not_called()

    def test_vscode_can_reuse_unique_live_ssh_forwarding_session(self):
        with patch.object(init,'nav_environment',return_value={}), \
             patch.object(init,'ssh_forwarded_environments',create=True,return_value=[{'DISPLAY':'localhost:10.0'}]), \
             patch.object(init.subprocess,'run',return_value=SimpleNamespace(returncode=0,stderr='')),patch('builtins.print'):
            self.assertEqual(init.windows_environment()['DISPLAY'],'localhost:10.0')

    def test_multiple_forwarded_displays_require_explicit_selection(self):
        with patch.object(init,'nav_environment',return_value={}), \
             patch.object(init,'ssh_forwarded_environments',return_value=[{'DISPLAY':'localhost:10.0'},{'DISPLAY':'localhost:11.0'}]), \
             patch.object(init.subprocess,'run',return_value=SimpleNamespace(returncode=0,stderr='')):
            with self.assertRaisesRegex(init.DesktopUnavailable,'多个有效SSH'):
                init.windows_environment()

    def test_forwarding_error_includes_actual_display_and_probe_failure(self):
        with patch.object(init,'nav_environment',return_value={'DISPLAY':'localhost:99.0'}), \
             patch.object(init.subprocess,'run',return_value=SimpleNamespace(returncode=1,stderr='unable to open display')):
            with self.assertRaisesRegex(init.DesktopUnavailable,'localhost:99.0.*unable to open display'):
                init.windows_environment()

    def test_glx_failure_does_not_report_window_as_usable(self):
        with patch.object(init,'wait_desktop',return_value={'DISPLAY':':7'}), \
             patch.object(init,'rviz_window_visible',return_value=True),patch('builtins.print') as output:
            self.render_error.return_value='OpenGL/GLX渲染失败'
            with self.assertRaisesRegex(RuntimeError,'GLX'):
                init.ensure_rviz()
        self.assertFalse(any('复用现有窗口' in str(call) for call in output.call_args_list))

"""Main's stack/desktop/pose bootstrap, without Docker, ROS or motion."""
import subprocess
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

from GuideBot.navigation import initialization as init
from GuideBot.navigation import stack


class InitializationTests(unittest.TestCase):
    def setUp(self):
        self.ready=patch.object(init,'wait_navigation_ready').start()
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
             patch.object(init.subprocess,'run',return_value=SimpleNamespace(returncode=0)) as inspect, \
             patch.object(init.subprocess,'Popen') as start,patch('builtins.print'):
            init.ensure_rviz()
        self.assertIn(':7',inspect.call_args.args[0]);start.assert_not_called()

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

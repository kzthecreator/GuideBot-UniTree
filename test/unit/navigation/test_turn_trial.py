"""Standalone tool authorizes one formal turn, never business tasks or Nav goals."""
import importlib.util,math
from contextlib import nullcontext
from pathlib import Path
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[3]
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
trial=load('turn_trial',ROOT/'tools/navigation/test_turn.py')
core=load('turn_only',ROOT/'runtime/navigation/g1_nav2/scripts/turn_only.py')

class TurnTrialTests(unittest.TestCase):
    def test_cancel_does_not_start_driver_or_release_other_motion(self):
        with patch.object(trial,'require_navigation'),patch.object(trial,'wait_navigation_ready'),patch.object(trial,'read_pose',return_value=dict(x=0,y=0,yaw=0)), \
             patch('GuideBot.navigation.assets.active_map',return_value={'map_id':'test'}),patch('GuideBot.navigation.lifecycle.acquire_owner'),patch('GuideBot.navigation.lifecycle.assert_checkout'), \
             patch('tools.navigation.common.tool_lock',return_value=nullcontext()),patch('builtins.input',return_value='q'),patch('builtins.print'), \
             patch('GuideBot.robot.motion.takeover.retire_existing') as retire,patch.object(trial,'IntegratedNavigator') as driver:
            self.assertEqual(trial.main([]),0)
        retire.assert_not_called();driver.assert_not_called()

    def test_check_does_not_connect_to_ros_or_motion(self):
        with patch.object(trial,'require_navigation') as navigation,patch.object(trial,'IntegratedNavigator') as driver,patch('builtins.print'):
            self.assertEqual(trial.main(['--check','--angle','-150','--health-mode','shared']),0)
        navigation.assert_not_called();driver.assert_not_called()

    def test_bad_angles_rejected_before_execution(self):
        for angle in ['0','180','nan','inf','-200']:
            with self.subTest(angle=angle),patch('sys.stderr'):
                with self.assertRaises(SystemExit):trial.arguments(['--angle',angle])

    def test_core_reuses_guarded_align_and_waits_still_before_arrived(self):
        events=[];save=lambda stage,**kw:events.append(stage)
        align=Mock(side_effect=lambda *a,**kw:events.append('guarded_align') or (.05,False))
        core.run_turn_only(dict(id='turn_test'),150,30,save=save,spin_until=lambda predicate,t:predicate(),
            enabled=lambda:True,current_pose=lambda:(0,0,.4,None),align=align,
            wait_stopped=lambda:events.append('stationary'),read_command=lambda:{'command':'next'},
            consume=Mock(),stopped=lambda:False,checkpoint=Mock(),spin=Mock())
        self.assertEqual(events,['ready_for_enable','presenting','guarded_align','stationary','arrived','finishing'])
        self.assertAlmostEqual(align.call_args.args[0],.4+math.radians(150))
        self.assertEqual(align.call_args.kwargs,{'local_reference':True})

    def test_no_enable_no_turn(self):
        align=Mock()
        with self.assertRaisesRegex(RuntimeError,'enable timeout'):
            core.run_turn_only(dict(id='turn_test'),150,30,save=Mock(),spin_until=lambda *a:False,
                enabled=lambda:False,current_pose=Mock(),align=align,wait_stopped=Mock(),read_command=Mock(),
                consume=Mock(),stopped=lambda:False,checkpoint=Mock(),spin=Mock())
        align.assert_not_called()

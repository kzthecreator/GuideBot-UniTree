import json
import math
from pathlib import Path
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch

from GuideBot.navigation import lifecycle as life
from GuideBot.navigation.navigator import Navigator
from GuideBot.navigation.stationary import motion_check

class StationaryChecks(unittest.TestCase):
    def test_motion_thresholds_and_wrapped_angles(self):
        reference=dict(x=0,y=0,yaw=math.pi-.01)
        self.assertFalse(motion_check(reference,dict(x=.01,y=0,yaw=-math.pi+.01))['moved'])
        self.assertTrue(motion_check(reference,dict(x=.1,y=0,yaw=reference['yaw']))['moved'])
        self.assertTrue(motion_check(dict(x=0,y=0,yaw=0),dict(x=0,y=0,yaw=.2))['moved'])
        with self.assertRaises(ValueError):motion_check(reference,dict(x=float('nan'),y=0,yaw=0))

    def test_bad_stationary_status_never_passes(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(life,'watcher_alive',return_value=True):
            p=Path(folder)/'pose-checkpoint.json';p.write_text('{"id":"snapshot","watcher_pid":123}')
            good=dict(checkpoint_id='snapshot',pid=123,raw_age_s=.1,updated=time.time(),ready=True,moved=False,fault=None)
            status=p.with_name('stationary-status.json')
            status.write_text(json.dumps(good));self.assertEqual(life.validate_stationary(p)['id'],'snapshot')
            for updates in [dict(moved=True),dict(fault='odom lost'),dict(updated=time.time()-3),dict(checkpoint_id='old'),dict(ready=False),dict(pid=456),dict(raw_age_s=2)]:
                status.write_text(json.dumps(dict(good,**updates)))
                with self.assertRaises(RuntimeError):life.validate_stationary(p)

    def test_blocked_confirmation_retries_before_parking_and_saves_checked_pose(self):
        with tempfile.TemporaryDirectory() as folder:
            order=[];runtime=Mock();runtime.token='resident'
            runtime.call.side_effect=lambda *a,**kw:order.append('park')
            checked_pose = dict(footprint_clear=True, raw_odom={})
            poses = iter([dict(footprint_clear=False), checked_pose])
            with patch.object(life,'STATE',Path(folder)),patch.object(life,'acquire_owner'),patch.object(life,'assert_checkout'), \
                 patch.object(life,'NavigationRuntime',return_value=runtime), \
                 patch('builtins.input',side_effect=lambda _:order.append('confirmed') or ''), \
                 patch.object(life,'read_pose',side_effect=lambda **kw: order.append('check') or next(poses)) as read, \
                 patch.object(life,'snapshot',side_effect=lambda *a,**kw:order.append('snapshot')) as snap, \
                 patch.object(life,'stop_monitors',side_effect=lambda:order.append('rviz_stop')), \
                 patch.object(life,'stop_stack') as stop,patch.object(life.atexit,'register'),patch('builtins.print') as printed:
                result=life.prepare_stationary_start(dict(map_id='m'),dict(point='point0'))
            self.assertEqual(order,['confirmed','check','confirmed','check','rviz_stop','park','snapshot'])
            self.assertEqual(read.call_count, 2)
            read.assert_called_with(snapshot=True, check_footprint=True)
            self.assertIn('RViz 保持打开', printed.call_args_list[0].args[0])
            self.assertIs(snap.call_args.kwargs['pose'], checked_pose)
            self.assertEqual(snap.call_args.kwargs['runtime_token'],'resident');stop.assert_not_called()
            self.assertIn('checkpoint',result)

    def test_declining_confirmation_does_not_stop_services(self):
        with patch.object(life,'acquire_owner'),patch.object(life,'assert_checkout'),patch('builtins.input',return_value='q'), \
             patch.object(life,'NavigationRuntime'),patch.object(life,'snapshot') as snap,patch.object(life,'stop_stack') as stop:
            with self.assertRaisesRegex(RuntimeError,'尚未确认定位'):life.prepare_stationary_start({}, {})
        snap.assert_not_called();stop.assert_not_called()

    def test_watcher_failure_during_initial_parking_cleans_owned_stack(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime=Mock();runtime.token='owned';runtime.call.return_value=dict(pose={})
            with patch.object(life,'STATE',Path(folder)),patch.object(life,'acquire_owner'),patch.object(life,'assert_checkout'), \
                 patch.object(life,'NavigationRuntime',return_value=runtime),patch('builtins.input',return_value=''), \
                 patch.object(life,'read_pose',return_value=dict(footprint_clear=True)), \
                 patch.object(life,'stop_monitors'),patch.object(life,'snapshot',side_effect=RuntimeError('watcher failed')), \
                 patch.object(life,'stop_stack') as stop:
                with self.assertRaisesRegex(RuntimeError,'watcher failed'):life.prepare_stationary_start({}, {})
            stop.assert_called_once()

class StackRestoreTests(unittest.TestCase):
    def data(self):return dict(id='checkpoint',map_id='m',map_sha256='digest',runtime_token='resident',point='point0',pose=dict(x=1,y=2,yaw=.3,covariance=[.1]*36))
    def test_restore_uses_retained_runtime_and_never_starts_new_container(self):
        order=[];data=self.data()
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'pose.json';path.write_text(json.dumps(data))
            runtime=Mock();runtime.status.return_value=dict(mode='standby')
            runtime.call.side_effect=lambda *a,**kw:order.append('resume') or {}
            with patch.object(life,'NavigationRuntime',return_value=runtime):stack=life.StationaryStack(dict(map_id='m'),path)
            with patch.object(life,'validate_stationary',side_effect=lambda *a:order.append('stationary_check') or data), \
                 patch.object(life,'fingerprint',return_value='digest'),patch.object(life,'container_running',return_value=True), \
                 patch.object(life.subprocess,'Popen') as spawn,patch.object(life,'assert_checkout'), \
                 patch.object(life,'stop_watcher',side_effect=lambda *a:order.append('watcher_stop')):
                stack.resume()
            self.assertEqual(order,['stationary_check','resume','stationary_check'])
            runtime.call.assert_called_once_with('resume',pose=data['pose']);spawn.assert_not_called()
            self.assertTrue(stack.started)

    def test_moved_or_changed_map_never_resumes(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'pose.json';path.write_text(json.dumps(self.data()))
            with patch.object(life,'NavigationRuntime') as runtime:
                stack=life.StationaryStack(dict(map_id='m'),path)
                for moved in [True,False]:
                    with patch.object(life,'validate_stationary',side_effect=RuntimeError('moved') if moved else None,return_value=self.data()), \
                         patch.object(life,'fingerprint',return_value='changed'):
                        with self.assertRaises(RuntimeError):stack.resume()
                runtime.return_value.call.assert_not_called()

    def test_suspend_saves_actor_snapshot_without_starting_another_ros_node(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'pose.json';path.write_text(json.dumps(self.data()))
            runtime=Mock();runtime.token='resident';runtime.call.return_value=dict(pose=dict(raw_odom={}))
            with patch.object(life,'NavigationRuntime',return_value=runtime):stack=life.StationaryStack(dict(map_id='m'),path)
            stack.started=True
            with patch.object(life,'snapshot') as save,patch.object(life,'stop_stack') as stop:
                stack.suspend('point1')
            save.assert_called_once_with(stack.config,path,'point1',pose=dict(raw_odom={}),runtime_token='resident')
            stop.assert_not_called();self.assertFalse(stack.started)

class NavigationLegTests(unittest.TestCase):
    def test_every_leg_gets_one_target_and_is_stopped_before_stationary(self):
        config=dict(map_id='m',waypoints={key:dict(x=i,y=0,yaw=0,audience_yaw=0) for i,key in enumerate(['point1','point2','point3'])})
        order=[];routes=[]
        class Driver:
            def __init__(self,options,emit,directory):
                self.emit=emit;routes.append(json.loads(Path(options['route']).read_text()))
            def go_to(self,p,t):order.append('move');self.emit('arrived',point_id=p,task_id=t)
            def finish_and_wait(self):order.append('bridge_stopped')
            def cancel_and_wait(self):pass
        stack=Mock();stack.resume.side_effect=lambda:order.append('restore');stack.suspend.side_effect=lambda p:order.append('saved_and_stopped')
        with tempfile.TemporaryDirectory() as folder,patch('GuideBot.navigation.nav2_05.NAV',Path(folder)), \
             patch('GuideBot.navigation.nav2_05.IntegratedNavigator',Driver):
            nav=Navigator(config,folder,threading.Event(),lifecycle=stack,
                before_move=lambda:order.append('audio_paused'),after_move=lambda:order.append('audio_resumed'),
                release=lambda:order.append('release'),acquire=lambda:order.append('acquire'))
            nav.navigate('point1');nav.navigate('point2');nav.close()
        for leg in [order[:8],order[8:]]:
            self.assertEqual(set(leg),set(['audio_paused','release','restore','move','bridge_stopped','saved_and_stopped','acquire','audio_resumed']))
            for first,second in [('audio_paused','release'),('release','move'),('restore','move'),
                                 ('move','bridge_stopped'),('bridge_stopped','saved_and_stopped'),
                                 ('bridge_stopped','acquire'),('acquire','audio_resumed'),('saved_and_stopped','audio_resumed')]:
                self.assertLess(leg.index(first),leg.index(second))
        self.assertEqual([r['points'][0]['id'] for r in routes],['point1','point2'])
        self.assertTrue(all(len(r['points'])==1 for r in routes))

    def test_restore_failure_never_sends_goal_or_resumes_audio(self):
        config=dict(map_id='m',waypoints={'point1':dict(x=0,y=0,yaw=0,audience_yaw=0)})
        stack=Mock();stack.resume.side_effect=RuntimeError('no fresh TF');resume=Mock()
        with tempfile.TemporaryDirectory() as folder,patch('GuideBot.navigation.nav2_05.IntegratedNavigator') as driver:
            nav=Navigator(config,folder,threading.Event(),task=1,lifecycle=stack,after_move=resume)
            with self.assertRaisesRegex(RuntimeError,'no fresh'):nav.navigate('point1')
        driver.assert_not_called();resume.assert_not_called();stack.close.assert_called_once()

"""Departure work may overlap narration but never ownership or the commit gate."""
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock,patch
from GuideBot.navigation.navigator import Navigator
from GuideBot.navigation.nav2_05 import IntegratedNavigator
from GuideBot.task.guide.departure import tail_start

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('departure_gate',ROOT/'runtime/navigation/g1_nav2/scripts/departure_gate.py')
gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)


class PreparationTests(unittest.TestCase):
    def test_departure_localization_wait_is_reported_once(self):
        emit = Mock()
        driver = IntegratedNavigator(dict(stations=[]), emit, '.')
        driver.started = time.monotonic()
        state = dict(run=driver.run, stage='localization_wait', point='point1',
                     recovery='awaiting_valid_stationary_localization',
                     departure_action='persistent_mismatch_relocalization',
                     departure_quality=dict(reason='pose_footprint_intersects_map'),
                     geometry_retry_n=5)
        with patch('GuideBot.navigation.nav2_05.read_json',
                   side_effect=[dict(state, run='old'), state, state]):
            for _ in range(3):
                driver.poll()
        emit.assert_called_once_with('departure_blocked', point='point1',
                                     reason='pose_footprint_intersects_map',
                                     retries=5)

    def test_permission_is_bound_to_run_and_expiration(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'gate'
            self.assertFalse(gate.committed(p,'new',100))
            for data in [dict(run='old',expires=110),dict(run='new',expires=99),dict(run='new',expires=221),dict(run='new',expires=True)]:
                p.write_text(json.dumps(data));self.assertFalse(gate.committed(p,'new',100))
            p.write_text('{"run":"new","expires":110}')
            self.assertTrue(gate.committed(p,'new',100))

    def test_prewarm_does_not_release_arms_or_pause_audio(self):
        config=dict(map_id='m',waypoints={'point1':dict(x=1,y=2,yaw=0,audience_yaw=0)})
        stack=Mock();release=Mock();pause=Mock()
        with tempfile.TemporaryDirectory() as d:
            n=Navigator(config,d,threading.Event(),task=1,lifecycle=stack,release=release,before_move=pause)
            n.driver=Mock()
            with patch.object(n,'_create_leg') as create:
                n.prepare('point1');n.preparation['thread'].join(2)
                n.prepare('point1')
            stack.resume.assert_called_once();create.assert_called_once_with('point1',deferred=True)
            release.assert_not_called();pause.assert_not_called()
            with self.assertRaises(ValueError):n.prepare('point2')

    def test_commit_follows_arm_release_and_arrival_handoff_is_parallel(self):
        config=dict(map_id='m',waypoints={'point1':dict(x=1,y=2,yaw=0,audience_yaw=0)})
        order=[];barrier=threading.Barrier(2)
        class Driver:
            def __init__(self,options,emit,directory):
                self.emit=emit
                self.deferred=options.get('deferred_departure')
            def go_to(self,p,t):self.point,self.token=p,t;order.append('prepared')
            def wait_preparation_boot(self):pass
            def commit_departure(self):
                assert self.deferred and 'released' in order
                order.append('commit');self.emit('arrived',point_id=self.point,task_id=self.token)
            def finish_and_wait(self):order.append('bridge_stopped')
            def cancel_and_wait(self):pass
        stack=Mock()
        def park(p):
            assert 'bridge_stopped' in order
            barrier.wait(1);order.append('parked')
        def acquire():
            assert 'bridge_stopped' in order
            barrier.wait(1);order.append('acquired')
        stack.suspend.side_effect=park
        with tempfile.TemporaryDirectory() as d,patch('GuideBot.navigation.nav2_05.NAV',Path(d)),patch('GuideBot.navigation.nav2_05.IntegratedNavigator',Driver):
            n=Navigator(config,d,threading.Event(),task=1,lifecycle=stack,
                release=lambda:order.append('released'),acquire=acquire,after_move=lambda:order.append('audio'))
            n.prepare('point1');n.preparation['thread'].join(2)
            self.assertEqual(order,['prepared'])
            n.navigate('point1');n.close()
        self.assertEqual(order[:4],['prepared','released','commit','bridge_stopped'])
        self.assertEqual(set(order[4:6]),{'parked','acquired'});self.assertEqual(order[-1],'audio')

    def test_parallel_operations_both_finish_before_error_propagates(self):
        n=object.__new__(Navigator);n.lifecycle=Mock()
        barrier=threading.Barrier(2);finished=[]
        def a():barrier.wait(1);raise RuntimeError('failed')
        def b():barrier.wait(1);finished.append(True)
        with self.assertRaisesRegex(RuntimeError,'failed'):n._parallel(a=a,b=b)
        self.assertEqual(finished,[True])

    def test_tail_uses_word_timestamps_and_missing_marker_keeps_wake(self):
        text='前文。以上是香洲创港中心的整体规划与配套情况。接下来，我们来看园区入驻企业的情况。'
        self.assertEqual(tail_start(dict(text=text,units=[dict(text_offset=0,start=0),dict(text_offset=3,start=12)])),12)
        self.assertIsNone(tail_start(dict(text='手工新讲稿',units=[])))

class FixedTailTests(unittest.TestCase):
    def test_resumed_playhead_locks_only_point1_and_prepares_once(self):
        from types import SimpleNamespace
        from GuideBot.task.guide.function_resume import FunctionResumeMixin
        obj=object.__new__(FunctionResumeMixin)
        data=dict(text='前文。以上是香洲创港中心的整体规划与配套情况。接下来，我们来看园区入驻企业的情况。',units=[dict(text_offset=3,start=204.312)])
        obj.planners={'point_1':SimpleNamespace(data=data)}
        obj.departure_markers={'point_1':204.312}
        obj.tour=SimpleNamespace(point={'id':'point_1'},phase='NARRATING',interaction='LISTENING',output_id='new-playback')
        obj.departure_prepare=Mock();obj.departure_prepared=False;obj.departure_release=None;obj.report=Mock();obj._set_audio_mode=Mock()
        obj.playback_offset=200.;obj.speaker=Mock();obj.speaker.estimated_played_seconds.return_value=4.
        self.assertTrue(obj._wake_allowed());obj.departure_prepare.assert_not_called()
        obj.speaker.estimated_played_seconds.return_value=4.4
        self.assertFalse(obj._wake_allowed());self.assertFalse(obj._wake_allowed())
        obj.departure_prepare.assert_called_once();obj._set_audio_mode.assert_called_once_with('off')
        obj.tour.point={'id':'point_2'}
        self.assertTrue(obj._wake_allowed())


class PassiveBridgeTests(unittest.TestCase):
    def test_live_bridge_does_not_send_zero_or_nonzero_before_enable(self):
        import ast,os,stat,math
        from types import SimpleNamespace
        source=ROOT/'runtime/navigation/g1_nav2/scripts/host_velocity_bridge_turn4.py'
        tree=ast.parse(source.read_text());cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Bridge')
        method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='tick')
        code=ast.Module(body=[method],type_ignores=[])
        now=100.
        namespace=dict(time=SimpleNamespace(monotonic=lambda:now),os=os,stat=stat,json=json,math=math)
        exec(compile(code,str(source),'exec'),namespace)
        with tempfile.TemporaryDirectory() as d:
            b=SimpleNamespace(args=SimpleNamespace(enable_file=str(Path(d)/'enable'),live=True,expected_fsm=801,defer_control=True,turn_floor=.8),
                sock=Mock(),policy=SimpleNamespace(output=lambda t:(.4,0,0),fault=None,last_stamp=now),
                interlock=SimpleNamespace(check=lambda armed,*a:None if armed else 'disabled'),health={},
                pending={},publisher=SimpleNamespace(get_subscription_count=lambda:1),count_publishers=lambda t:1,
                rpc_ready_since=90.,last_query=99.9,fsm=801,fsm_time=100.,started=90.,owned=False,
                counts=dict(accepted=0,rejected=0),ack_time=0.,last_output=None,last_reason=None,last_report=0.,
                enable_token='token',send_velocity=Mock(),event=Mock(),request=Mock())
            b.sock.recv.side_effect=BlockingIOError
            namespace['tick'](b);b.send_velocity.assert_not_called();self.assertFalse(b.owned)
            Path(b.args.enable_file).write_text('token');os.chmod(b.args.enable_file,0o600)
            namespace['tick'](b);b.send_velocity.assert_called_once_with((0.,0.,0.));self.assertTrue(b.owned)

"""Full-tour state/event contract; no SDK, ROS, cloud, speaker or movement."""
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from GuideBot.tour.controller import TourController
from GuideBot.tour.integrated_navigation import IntegratedNavigator
from GuideBot.tour.registration import atomic_json


def controller():
    return TourController([dict(id='s'+str(i), name=str(i), script='甲。乙。',
        segments=[dict(key=str(i)+'a',text='甲。'),dict(key=str(i)+'b',text='乙。')])
        for i in range(3)], 'test-bundle', session_id='test', integrated=True)


def arrive(c):
    c.dispatch('arrived', point_id=c.nav_target, task_id=c.nav_task)


def drain_point(c):
    for _ in range(2):
        c.dispatch('playback_drained',response_id=c.output_id)


class FlowTests(unittest.TestCase):
    def test_three_stations_and_last_station_waits_for_navigation_cleanup(self):
        c=controller()
        effects=c.dispatch('start')
        self.assertEqual(effects[0]['kind'],'navigate')
        self.assertEqual(effects[0]['point_id'],'s0')
        self.assertIsNone(c.output_id)
        for i in range(3):
            arrive(c)
            self.assertEqual(c.point_index,i)
            self.assertEqual(c.phase,'NARRATING')
            drain_point(c)
            self.assertEqual(c.phase,'FINISHING' if i==2 else 'NAVIGATING')
        self.assertIsNone(c.output_id)
        c.dispatch('navigation_finished')
        self.assertEqual(c.phase,'COMPLETED')
        self.assertEqual(c.dispatch('speech_started',turn=99),[])

    def test_repeated_questions_resume_current_segment_never_advance_a_station(self):
        c=controller(); c.dispatch('start'); arrive(c)
        c.dispatch('playback_drained',response_id=c.output_id)
        old=c.output_id
        for turn in (1,2):
            c.dispatch('speech_started',turn=turn)
            c.dispatch('speech_interrupted',turn=turn)
            c.dispatch('speech_stopped',turn=turn)
            c.dispatch('answer_started',turn=turn,response_id='a'+str(turn))
            c.dispatch('answer_audio',response_id='a'+str(turn))
        c.dispatch('playback_drained',response_id=old)
        c.dispatch('answer_done',response_id='a1',status='completed')
        c.dispatch('playback_drained',response_id='a1')
        self.assertEqual(c.answer_id,'a2')
        c.dispatch('answer_done',response_id='a2',status='completed')
        self.assertEqual(c.interaction,'ANSWERING')
        effects=c.dispatch('playback_drained',response_id='a2')
        self.assertEqual(effects[-1]['key'],'0b')
        self.assertEqual(c.point_index,0)
        c.dispatch('playback_drained',response_id=c.output_id)
        self.assertEqual(c.nav_target,'s1')

    def test_no_speech_or_gestures_while_walking_and_stale_arrival_is_rejected(self):
        c=controller(); c.dispatch('start'); task=c.nav_task
        c.dispatch('arrived',point_id='s0',task_id='stale')
        self.assertEqual(c.phase,'NAVIGATING')
        c.dispatch('speech_started',turn=1)
        c.dispatch('speech_interrupted',turn=1)
        effects=c.dispatch('answer_started',response_id='cloud',turn=1)
        self.assertEqual(effects,[dict(kind='discard_answer',response_id='cloud')])
        self.assertIsNone(c.output_id)
        c.dispatch('arrived',point_id='s0',task_id=task)
        drain_point(c)
        c.dispatch('arrived',point_id='s0',task_id=task)
        self.assertEqual(c.phase,'NAVIGATING')
        self.assertEqual(c.point_index,0)

    def test_navigation_pause_is_a_stop_not_automatic_resume(self):
        c=controller(); c.dispatch('start')
        effects=c.dispatch('pause')
        self.assertEqual(c.phase,'FAULT')
        self.assertIn(dict(kind='cancel_navigation'),effects)
        self.assertEqual(c.dispatch('resume'),[])


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.events=[]
        self.nav=IntegratedNavigator(dict(stations=[
            dict(navigation_id='p'+str(i+1),speech_id='s'+str(i)) for i in range(3)]),
            lambda kind,**fields:self.events.append((kind,fields)),self.tmp.name)
        self.nav.status=Path(self.tmp.name)/'status.json'
        self.nav.command=Path(self.tmp.name)/'command.json'
        self.nav.started=time.monotonic()

    def status(self,**fields):
        atomic_json(self.nav.status,dict(run=self.nav.run,updated=time.time(),**fields))


    def test_first_departure_uses_configured_navigation_root_and_locks_once(self):
        root=Path(self.tmp.name)/'external-navigation'
        config=dict(navigation_root=str(root),route=str(root/'routes/test.json'),
                    stations=[dict(navigation_id='p1',speech_id='s0')])
        session=Path(self.tmp.name)/'voice-session'
        nav=IntegratedNavigator(config,lambda *a,**k:None,session)
        process=MagicMock();process.poll.return_value=None
        with patch('GuideBot.tour.integrated_navigation.subprocess.Popen',return_value=process) as launch, \
             patch('GuideBot.tour.integrated_navigation.threading.Thread'):
            nav.go_to('s0','first-task')
            self.assertEqual(nav.pending,(0,'s0','first-task'))
            self.assertTrue((root/'runtime/full_tour.lock').is_file())
            lease=json.loads((root/'logs/full_tour_lease.json').read_text())
            self.assertEqual(lease['run'],nav.run)
            self.assertGreater(lease['expires'],time.time())
            argv=launch.call_args.args[0]
            self.assertIn(str(root/'scripts/tour_integrated.py'),argv)
            self.assertIn(str(root/'routes/test.json'),argv)
            # Two clients using the same external runner must share its real lock.
            second=IntegratedNavigator(config,lambda *a,**k:None,Path(self.tmp.name)/'second')
            with self.assertRaisesRegex(RuntimeError,'Another integrated navigation'):
                second.go_to('s0','second-task')
            process.poll.return_value=0
            nav.cancel()
            self.assertIsNone(nav.lockfile)
            self.assertIsNone(nav.stream)

    def test_presenting_and_old_run_do_not_trigger_narration(self):
        self.nav.pending=(0,'s0','task')
        self.status(stage='presenting',point='p1',index=1)
        self.nav.poll(); self.assertFalse(self.events)
        atomic_json(self.nav.status,dict(run='old',stage='arrived',point='p1',index=1))
        self.nav.poll(); self.assertFalse(self.events)
        self.status(stage='arrived',point='p1',index=1)
        self.nav.poll(); self.nav.poll()
        self.assertEqual(self.events,[('arrived',dict(point_id='s0',task_id='task'))])

    def test_next_bound_to_previous_station_and_run(self):
        self.nav.current_index=0
        self.status(stage='arrived',point='p1',index=1)
        self.nav.go_to('s1','next-task')
        command=json.loads(self.nav.command.read_text())
        self.assertEqual((command['run'],command['point'],command['index']),
                         (self.nav.run,'p1',1))
        self.nav.poll(); self.assertFalse(self.events)
        self.status(stage='arrived',point='p2',index=2)
        self.nav.poll()
        self.assertEqual(self.events[0][1]['point_id'],'s1')

    def test_final_release_and_done_ack(self):
        self.nav.current_index=2
        self.status(stage='arrived',point='p3',index=3)
        self.nav.finish(); self.nav.poll()
        self.assertFalse(self.events)
        self.status(stage='done')
        self.nav.poll()
        self.assertEqual(self.events,[('navigation_finished',{})])

    def test_early_done_and_stale_station_fail(self):
        self.status(stage='done')
        with self.assertRaises(RuntimeError): self.nav.poll()
        self.nav.pending=(0,'s0','task')
        atomic_json(self.nav.status,dict(run=self.nav.run,stage='arrived',point='p1',index=1,updated=0))
        with self.assertRaises(RuntimeError): self.nav.poll()

    def test_turn_watchdog_stops_unmoving_command_and_accepts_real_progress(self):
        source=Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts/full_tour_protocol.py'
        spec=importlib.util.spec_from_file_location('turn_protocol',source)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        guard=module.TurnProgress()
        guard.check(0,0,0,0,False);guard.check(20,0,0,0,False)
        guard.check(21,0,0,0,True)
        # Last inactive observation was t=20; eight commanded seconds without progress fail.
        with self.assertRaisesRegex(RuntimeError,'no odometry progress'):
            guard.check(29,0,0,.01,True)
        guard=module.TurnProgress()
        guard.check(0,0,0,3.13,True)
        guard.check(7,0,0,-3.10,True)  # Actual rotation across the +/-pi boundary.
        guard.check(14,.04,0,-3.10,True)
        guard.check(20,.04,0,-3.10,False)  # Guarded stop is not motion failure.

    def test_lease_expired_missing_wrong_session_and_nan_fail(self):
        source=Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts/full_tour_protocol.py'
        spec=importlib.util.spec_from_file_location('lease',source)
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        path=Path(self.tmp.name)/'lease.json'
        with self.assertRaises(RuntimeError):module.require_lease(path,'run',now=100)
        for data in (dict(run='run',expires=99),dict(run='old',expires=101),dict(run='run',expires=float('nan'))):
            path.write_text(json.dumps(data))
            with self.assertRaises(RuntimeError):module.require_lease(path,'run',now=100)
        path.write_text(json.dumps(dict(run='run',expires=101)))
        module.require_lease(path,'run',now=100)


if __name__=='__main__':unittest.main()

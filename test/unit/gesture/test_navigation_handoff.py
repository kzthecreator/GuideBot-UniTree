"""Real scheduler + transport acknowledgement, with native/ROS calls replaced."""
import tempfile
import json
import time
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from GuideBot.actions.catalog import Catalog
from GuideBot.actions.service import GestureService
from GuideBot.asset_store import AssetStore
from GuideBot.task.guide.session import TourSession
from runtime.ipc.transport import ROSGestureService

class NavigationHandoffTests(unittest.TestCase):
    def test_cancel_is_acknowledged_before_release_and_scheduler_survives_next_point(self):
        with tempfile.TemporaryDirectory() as root:
            owned=[True];events=[];ready=threading.Event();second=threading.Event()
            second_command=threading.Event()
            transport=ROSGestureService(root,catalog=Catalog(),root=root,managed=True)
            transport.running=True
            def observe(kind,**details):
                events.append(kind)
                if kind=='gesture.navigation_ready':ready.set()
                if kind=='gesture.mode' and details.get('response_id')=='second':second.set()
                if kind=='gesture.command' and details.get('response_id')=='second':second_command.set()
            transport.callback=observe
            class Executor:
                def handle(self,kind,event):
                    if not owned[0]:raise RuntimeError('fixture: upper body already released')
                    return {'mode':'robot'}
            service=GestureService(root,on_event=lambda kind,**fields:transport._event(kind,fields),
                planner=SimpleNamespace(semantic=False,realtime_planning=False),executor=Executor())
            transport.submit=service.submit
            service.mode='speaking';service.speaking_response='first'
            def release(*args):
                owned[0]=False
                events.append('navigation.release')
            session=TourSession.__new__(TourSession)
            session.navigation_quiesced_response_id = None
            session.tour=Mock()
            session.tour.snapshot.return_value={'phase':'NARRATING'}
            session.tour.dispatch.return_value=[dict(kind='navigate',point_id='point_2',task_id='nav')]
            session.gestures=transport;session.prepared_gestures={'segments':{}}
            session.navigator=Mock();session.navigator.go_to.side_effect=release
            session.report=Mock();session.candidate_deadline=None
            service.start()
            try:
                session._dispatch('playback_drained',response_id='first')
                self.assertTrue(ready.wait(1),'No acknowledgement before navigation release')
                self.assertLess(events.index('gesture.navigation_ready'),events.index('navigation.release'))
                self.assertFalse(service.stopping.is_set())
                owned[0]=True
                prepared=AssetStore().get('guide_point2_company_wall')['actions']
                prepared=dict(prepared,plans=prepared['plans'][:1])
                service.submit('prepared','second',text=json.dumps(prepared))
                service.submit('playback','second',origin=time.monotonic())
                self.assertTrue(second.wait(1),'Second point never enters speaking mode')
                self.assertTrue(second_command.wait(3),'Second point never executes its prepared action')
                self.assertFalse(service.stopping.is_set())
                self.assertNotIn('gesture.error',events)
            finally:service.close()

    def test_failed_handoff_does_not_start_navigation(self):
        session=TourSession.__new__(TourSession)
        session.navigation_quiesced_response_id = None
        session.tour=Mock();session.tour.snapshot.return_value={}
        session.tour.dispatch.return_value=[dict(kind='navigate',point_id='point_2',task_id='nav')]
        session.gestures=Mock();session.prepared_gestures={}
        session.gestures.quiesce_for_navigation.side_effect=RuntimeError('fixture: no acknowledgement')
        session.navigator=Mock()
        with self.assertRaises(RuntimeError):
            session._dispatch('playback_drained',response_id='first')
        session.navigator.go_to.assert_not_called()

    def test_final_guide_completion_waits_for_handoff_before_reporting_complete(self):
        session=TourSession.__new__(TourSession)
        session.navigation_quiesced_response_id = None
        session.tour=Mock();session.tour.snapshot.return_value={'phase':'NARRATING'}
        session.tour.dispatch.return_value=[dict(kind='completed')]
        session.gestures=Mock();session.prepared_gestures={}
        sequence=[]
        session.gestures.quiesce_for_navigation.side_effect=lambda rid:sequence.append('quiescent')
        session.report=Mock(side_effect=lambda *args,**kwargs:sequence.append('completed'))
        session._dispatch('playback_drained',response_id='last')
        self.assertEqual(sequence,['quiescent','completed'])
        session.gestures.submit.assert_not_called()

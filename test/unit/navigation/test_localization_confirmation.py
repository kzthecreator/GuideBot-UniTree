import importlib.util
import json
import math
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

SCRIPT=Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts/localization_confirmation.py'
spec=importlib.util.spec_from_file_location('confirmation_policy_tests',SCRIPT)
confirmation=importlib.util.module_from_spec(spec);spec.loader.exec_module(confirmation)

class StabilityTests(unittest.TestCase):
    def test_half_second_of_new_estimates_is_required(self):
        tracker=confirmation.PoseStability()
        for i in range(5):
            tracker.observe(1+i,.1*i,1.,2.,.1)
            self.assertFalse(tracker.stable(.1*i))
        tracker.observe(6,.5,1.001,2.,.101)
        self.assertTrue(tracker.stable(.5));self.assertFalse(tracker.stable(1.1))

    def test_old_or_repeated_feedback_is_not_convergence(self):
        tracker=confirmation.PoseStability();tracker.reset(after_ns=100)
        for i in range(10):tracker.observe(99,i*.1,0,0,0)
        self.assertFalse(tracker.stable(.9))
        for i in range(10):tracker.observe(101,i*.1,0,0,0)
        self.assertEqual(len(tracker.history),1);self.assertFalse(tracker.stable(.9))

    def test_translation_yaw_or_feedback_gap_prevent_convergence(self):
        for which in ('translation','yaw','gap'):
            t=confirmation.PoseStability()
            for i in range(7):
                now=i*.1 if which!='gap' else i*.4
                t.observe(i+1,now,i*.01 if which=='translation' else 0,0,i*.02 if which=='yaw' else 0)
            self.assertFalse(t.stable(now),which)

    def test_wrapped_heading_is_stable_and_jump_requires_new_window(self):
        t=confirmation.PoseStability()
        for i in range(6):t.observe(i+1,i*.1,0,0,math.pi+(-1)**i*.005)
        self.assertTrue(t.stable(.5))
        t.observe(7,.6,.1,0,math.pi);self.assertFalse(t.stable(.6))
        for i in range(7,13):t.observe(i+1,i*.1,.1,0,math.pi)
        self.assertTrue(t.stable(1.2))

class CadenceTests(unittest.TestCase):
    def request(self,token='arrival',now=0):return dict(token=token,phase='arrival',expires_monotonic=now+2,after_ns=0)
    def test_fast_updates_follow_fresh_scan_not_two_second_keepalive(self):
        c=confirmation.ConfirmationControl();c.request(self.request(),0)
        for i in range(1,5):
            now=i*.1;c.scan(i,now);c.odom(now)
            self.assertTrue(c.request_due(now));c.sent(now)
            self.assertFalse(c.request_due(now))
            c.pose(i,now,0,0,0)
        self.assertEqual(c.forced_updates,4)
        self.assertFalse(c.request_due(1.))

    def test_force_requests_wait_for_feedback_or_bounded_retry(self):
        c=confirmation.ConfirmationControl();c.request(self.request(),0)
        c.scan(1,.1);c.odom(.1);c.sent(.1)
        c.scan(2,.2);c.odom(.2);self.assertFalse(c.request_due(.2))
        c.pose(1,.21,0,0,0);self.assertTrue(c.request_due(.21))

    def test_rviz_initial_pose_boosts_until_stable_then_returns_to_normal(self):
        c=confirmation.ConfirmationControl();c.initial_pose(100,0)
        self.assertTrue(c.confirming);self.assertTrue(c.automatic)
        for i in range(6):c.pose(100+i,i*.1,1.,2.,0.)
        self.assertTrue(c.confirmed);self.assertFalse(c.confirming)
        c.initial_pose(200,1.);self.assertTrue(c.confirming);self.assertFalse(c.confirmed)

    def test_arrival_keeps_evidence_fresh_and_detects_motion_until_caller_exits(self):
        c=confirmation.ConfirmationControl();c.request(self.request(),0)
        for i in range(6):c.pose(100+i,i*.1,0,0,0)
        self.assertTrue(c.confirmed);self.assertTrue(c.confirming)
        c.pose(106,.6,.1,0,0);self.assertFalse(c.confirmed)
        c.request({},.61);self.assertFalse(c.confirming)

    def test_expired_request_and_stale_sensors_never_keep_boost_running(self):
        c=confirmation.ConfirmationControl();c.request(self.request(),0)
        c.scan(1,.1);c.odom(.1)
        self.assertFalse(c.request_due(1.))
        c.request({},3.);self.assertFalse(c.confirming)

class LeaseTests(unittest.TestCase):
    def test_status_requires_matching_token_and_fresh_actual_feedback(self):
        with tempfile.TemporaryDirectory() as folder:
            request,status=Path(folder)/'request.json',Path(folder)/'status.json'
            lease=confirmation.ConfirmationLease('arrival',request=request,status=status)
            with lease:
                good=dict(token=lease.token,stable=True,updated_monotonic=time.monotonic(),pose_age_s=.01)
                confirmation.atomic_json(status,good);self.assertTrue(lease.stable())
                for update in [dict(token='old'),dict(pose_age_s=2),dict(updated_monotonic=time.monotonic()-1)]:
                    confirmation.atomic_json(status,dict(good,**update));self.assertFalse(lease.stable())
            self.assertFalse(request.exists());self.assertFalse(lease.thread.is_alive())

    def test_another_live_owner_is_not_overwritten_and_cancel_cleans_request(self):
        with tempfile.TemporaryDirectory() as folder:
            request=Path(folder)/'request.json'
            with confirmation.ConfirmationLease('arrival',request=request):
                with self.assertRaisesRegex(RuntimeError,'Another'):
                    with confirmation.ConfirmationLease('initialization',request=request):pass
            self.assertFalse(request.exists())

    def test_timeout_does_not_report_arrived_and_removes_request(self):
        with tempfile.TemporaryDirectory() as folder:
            request,status=Path(folder)/'request.json',Path(folder)/'status.json'
            with self.assertRaisesRegex(RuntimeError,'did not stabilize'):
                with confirmation.ConfirmationLease('arrival',request=request,status=status) as lease:
                    lease.wait(lambda:None,timeout=.001)
            self.assertFalse(request.exists())

class MaintainerIntegrationTests(unittest.TestCase):
    def test_real_maintainer_loop_continues_scan_updates_after_stable(self):
        import contextlib
        import io
        import sys
        from types import SimpleNamespace
        from unittest.mock import Mock
        clock=SimpleNamespace(now=100.,step=0,force=False,requests=[],initialized=False)
        callbacks={};statuses=[]
        def header(frame):
            ns=round(clock.now*1e9)
            return SimpleNamespace(frame_id=frame,stamp=SimpleNamespace(sec=ns//10**9,nanosec=ns%10**9))
        def pose_message():
            return SimpleNamespace(header=header('map'),pose=SimpleNamespace(pose=SimpleNamespace(
                position=SimpleNamespace(x=1.,y=2.),orientation=SimpleNamespace(x=0.,y=0.,z=0.,w=1.))))
        def call_async(_):
            clock.force=True;clock.requests.append(clock.now)
            return SimpleNamespace(done=lambda:True,exception=lambda:None)
        node=Mock()
        node.create_subscription.side_effect=lambda cls,topic,callback,qos:callbacks.setdefault(topic,callback)
        node.create_client.return_value=SimpleNamespace(call_async=call_async,service_is_ready=lambda:True)
        node.get_clock.return_value=SimpleNamespace(now=lambda:SimpleNamespace(nanoseconds=round(clock.now*1e9)))
        def spin(*_,**kw):
            clock.step+=1;clock.now=100.+clock.step*.05
            message=pose_message();message.header=header('odom');message.child_frame_id='base_link'
            callbacks['/odom'](message)
            if clock.step==2:
                clock.initialized=True;callbacks['/initialpose'](pose_message())
            if clock.step%2==0:
                callbacks['/scan'](SimpleNamespace(header=header('base_link'),range_min=.1,range_max=10,ranges=[1.]))
                if clock.force and clock.initialized:
                    clock.force=False;callbacks['/amcl_pose'](pose_message())
        fake_ros=SimpleNamespace(init=lambda:None,create_node=lambda _:node,ok=lambda:True,spin_once=spin,shutdown=lambda:None)
        fake_modules={
            'rclpy':fake_ros,
            'rclpy.qos':SimpleNamespace(QoSProfile=Mock(),DurabilityPolicy=SimpleNamespace(TRANSIENT_LOCAL=1),qos_profile_sensor_data=object()),
            'geometry_msgs.msg':SimpleNamespace(PoseWithCovarianceStamped=object),
            'nav_msgs.msg':SimpleNamespace(Odometry=object),
            'sensor_msgs.msg':SimpleNamespace(LaserScan=object),
            'std_srvs.srv':SimpleNamespace(Empty=SimpleNamespace(Request=lambda:object())),
            'localization_confirmation':confirmation,
        }
        with patch.dict(sys.modules,fake_modules):
            spec=importlib.util.spec_from_file_location('maintainer_loop_test',SCRIPT.with_name('maintain_motion_localization.py'))
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with patch.object(module.time,'monotonic',side_effect=lambda:clock.now), \
             patch.object(module,'read_json',return_value={}), \
             patch.object(module,'atomic_json',side_effect=lambda path,data:statuses.append(data)), \
             patch.object(sys,'argv',['maintainer','--duration','3.2']),contextlib.redirect_stdout(io.StringIO()):
            module.main()
        stable=next(status for status in statuses if status['stable'])
        fast=[at for at in clock.requests if at<=stable['updated_monotonic']]
        normal=[at for at in clock.requests if at>stable['updated_monotonic']]
        self.assertGreaterEqual(len(fast),5)
        self.assertTrue(all(b-a<=.101 for a,b in zip(fast,fast[1:])))
        self.assertFalse(stable['confirming'])
        self.assertGreater(len(normal),15)
        self.assertLessEqual(normal[0]-stable['updated_monotonic'],.101)
        self.assertTrue(all(b-a<=.101 for a,b in zip(normal,normal[1:])))
        self.assertFalse(statuses[-1]['confirming'])

class PostMotionTests(unittest.TestCase):
    def odom(self,c,now,x):
        c.odom(now,x,0,0,round((now+1)*1e9))

    def stop(self,c,start=0):
        for i in range(8):self.odom(c,start+i*.05,i*.03)
        self.assertEqual(c.motion.state,'moving')
        for i in range(8,20):self.odom(c,start+i*.05,.21)
        self.assertEqual(c.motion.state,'stationary')
        self.assertTrue(c.confirming)
        return start+.95

    def test_initial_stationary_does_not_trigger(self):
        c=confirmation.ConfirmationControl()
        for i in range(20):self.odom(c,i*.05,0)
        self.assertEqual(c.motion.state,'stationary')
        self.assertFalse(c.confirming)

    def test_stop_requires_new_half_second_and_each_cycle_repeats(self):
        c=confirmation.ConfirmationControl()
        for start in (0,3):
            now=self.stop(c,start)
            self.assertEqual(c.phase,'post_motion')
            for i in range(6):
                at=now+i*.1;stamp=round((at+1)*1e9)
                self.odom(c,at,.21);c.scan(stamp,at)
                self.assertTrue(c.request_due(at));c.sent(at)
                c.pose(stamp,at,1,2,0)
                self.assertEqual(c.confirmed,i==5)
            self.assertFalse(c.confirming)
            self.assertFalse(c.post_motion_pending)

    def test_movement_discards_incomplete_confirmation(self):
        c=confirmation.ConfirmationControl();now=self.stop(c)
        for i in range(4):c.pose(round((now+1+i*.1)*1e9),now+i*.1,0,0,0)
        self.odom(c,now+.35,.5)
        self.assertFalse(c.confirmed);self.assertFalse(c.confirming)
        self.assertEqual(len(c.tracker.history),0)

    def test_explicit_lease_survives_stop_and_expiry_keeps_pending_boost(self):
        c=confirmation.ConfirmationControl()
        c.request(dict(token='owner',phase='arrival',after_ns=0,expires_monotonic=2),0)
        now=self.stop(c)
        self.assertEqual(c.token,'owner');self.assertEqual(c.phase,'arrival')
        c.request({},now)
        self.assertEqual(c.phase,'post_motion');self.assertTrue(c.confirming)

    def test_duplicate_and_sparse_odometry_cannot_establish_stop(self):
        c=confirmation.ConfirmationControl()
        self.odom(c,0,0);self.odom(c,.05,.1)
        for i in range(1,10):self.odom(c,i*.2,.1)
        self.assertEqual(c.motion.state,'moving');self.assertFalse(c.confirming)
        last=c.motion.last_stamp
        for i in range(20):c.odom(3+i*.05,.1,0,0,last)
        self.assertEqual(c.motion.state,'moving')

    def test_heading_wrap_is_not_movement(self):
        m=confirmation.MotionTransition(confirmation.settings())
        for i in range(20):m.observe(i+1,i*.05,0,0,math.pi+(-1)**i*.005)
        self.assertEqual(m.state,'stationary')

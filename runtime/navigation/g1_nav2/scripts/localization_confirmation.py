"""Bounded pose history and scoped requests for scan-paced AMCL confirmation.

Pure Python: shared by the ROS maintainer, initial-pose tool and tour runner.
No localization, goal or velocity publisher lives here.
"""
from collections import deque
import fcntl
import json
import math
from pathlib import Path
import threading
import time
import uuid

ROOT=Path(__file__).resolve().parents[1]
CONFIG=ROOT/'config/localization_confirmation.json'
REQUEST=ROOT/'logs/localization_confirmation_request.json'
STATUS=ROOT/'logs/localization_confirmation_status.json'


def settings(path=CONFIG):
    cfg=json.loads(Path(path).read_text())
    defaults=dict(stationary_window_s=.45,stationary_minimum_s=.3,stationary_position_tolerance_m=.02,
                  stationary_yaw_tolerance_rad=.03,stationary_maximum_feedback_gap_s=.15)
    for key,value in defaults.items():cfg.setdefault(key,value)
    for key in ('stable_seconds','position_tolerance_m','yaw_tolerance_deg','maximum_feedback_gap_s','maximum_data_age_s'):
        if type(cfg.get(key)) not in (int,float) or not math.isfinite(cfg[key]) or cfg[key]<=0:
            raise ValueError('Invalid localization confirmation '+key)
    for key in defaults:
        if type(cfg[key]) not in (int,float) or not math.isfinite(cfg[key]) or cfg[key]<=0:
            raise ValueError('Invalid stationary threshold '+key)
    if cfg['stationary_window_s']<cfg['stationary_minimum_s']:
        raise ValueError('Stationary window cannot be shorter than its minimum span')
    if type(cfg.get('minimum_estimates')) is not int or cfg['minimum_estimates']<3:
        raise ValueError('Localization confirmation requires at least three estimates')
    return cfg


def read_json(path):
    try:
        value=json.loads(Path(path).read_text())
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError):return {}


def atomic_json(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name('.'+path.name+'.'+uuid.uuid4().hex)
    try:
        temporary.write_text(json.dumps(data,allow_nan=False));temporary.replace(path)
    finally:temporary.unlink(missing_ok=True)


class PoseStability:
    def __init__(self,cfg=None):
        self.cfg=cfg or settings();self.history=deque(maxlen=128)
        self.after_ns=0

    def reset(self,after_ns=0):
        self.history.clear();self.after_ns=after_ns

    def observe(self,stamp_ns,received,x,y,yaw):
        if (stamp_ns<self.after_ns or stamp_ns<=0 or
            not all(math.isfinite(v) for v in (received,x,y,yaw))):return False
        if self.history and (stamp_ns<=self.history[-1][1] or received<=self.history[-1][0]):return False
        self.history.append((received,stamp_ns,x,y,yaw))
        cutoff=received-self.cfg['stable_seconds']
        # Retain one sample at/before the window boundary, not just samples
        # inside it; otherwise a 10Hz stream can never span a full 0.5 seconds.
        while len(self.history)>1 and self.history[1][0]<=cutoff:self.history.popleft()
        return True


    def stable(self,now):
        h=list(self.history);cfg=self.cfg
        if len(h)<cfg['minimum_estimates']:return False
        if not -1e-6<=now-h[-1][0]<=cfg['maximum_data_age_s']:return False
        if h[-1][0]-h[0][0]<cfg['stable_seconds']-1e-6:return False
        if any(b[0]-a[0]>cfg['maximum_feedback_gap_s'] for a,b in zip(h,h[1:])):return False
        for a in h:
            for b in h:
                if math.hypot(a[2]-b[2],a[3]-b[3])>cfg['position_tolerance_m']:return False
                if abs(math.atan2(math.sin(a[4]-b[4]),math.cos(a[4]-b[4])))>math.radians(cfg['yaw_tolerance_deg']):return False
        return True


class MotionTransition:
    """Detect actual odometry movement followed by the existing quiet window."""
    def __init__(self,cfg):
        self.cfg=cfg;self.history=deque(maxlen=128)
        self.last_stamp=0;self.state=None

    def observe(self,stamp_ns,now,x,y,yaw):
        if stamp_ns<=self.last_stamp or not all(math.isfinite(v) for v in (now,x,y,yaw)):return None
        cfg=self.cfg;previous=self.history[-1] if self.history else None
        self.last_stamp=stamp_ns
        changed=False
        if previous is not None:
            changed=(math.hypot(x-previous[1],y-previous[2])>=cfg['stationary_position_tolerance_m'] or
                     abs(math.atan2(math.sin(yaw-previous[3]),math.cos(yaw-previous[3])))>=cfg['stationary_yaw_tolerance_rad'])
            if now-previous[0]>cfg['stationary_maximum_feedback_gap_s']:self.history.clear()
        self.history.append((now,x,y,yaw))
        while self.history and self.history[0][0]<now-cfg['stationary_window_s']:
            self.history.popleft()
        moving=changed or any(math.hypot(px-x,py-y)>=cfg['stationary_position_tolerance_m'] or
            abs(math.atan2(math.sin(angle-yaw),math.cos(angle-yaw)))>=cfg['stationary_yaw_tolerance_rad']
            for _,px,py,angle in self.history)
        quiet=(not moving and len(self.history)>1 and
               now-self.history[0][0]>=cfg['stationary_minimum_s']-1e-6)
        new='moving' if moving else 'stationary' if quiet else self.state
        if new!=self.state:
            previous=self.state;self.state=new
            if new=='moving':return 'moving'
            if previous=='moving' and new=='stationary':return 'stopped'
        return None



class ConfirmationLease:
    """Heartbeat keeps arrival confirmation scoped to a living caller."""
    def __init__(self,phase,after_ns=0,request=REQUEST,status=STATUS):
        self.phase,self.after_ns=phase,after_ns
        self.request,self.status=Path(request),Path(status)
        self.token=uuid.uuid4().hex;self.stopped=threading.Event()
        self.thread=None;self.error=None
        self.lock=None

    def renew(self):
        atomic_json(self.request,dict(token=self.token,phase=self.phase,after_ns=self.after_ns,
            expires_monotonic=time.monotonic()+2.))

    def __enter__(self):
        self.request.parent.mkdir(parents=True,exist_ok=True)
        self.lock=self.request.with_suffix('.lock').open('a')
        try:
            fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            old=read_json(self.request)
            if old.get('expires_monotonic',0)>time.monotonic():
                raise RuntimeError('Another localization confirmation is active')
            self.renew()
        except BaseException as error:
            self.lock.close();self.lock=None
            if isinstance(error,BlockingIOError):raise RuntimeError('Another localization confirmation is active') from None
            raise
        def heartbeat():
            while not self.stopped.wait(.4):
                try:self.renew()
                except Exception as error:self.error=error;return
        self.thread=threading.Thread(target=heartbeat,name='localization-confirmation',daemon=True)
        try:self.thread.start()
        except BaseException:
            self.thread=None;self.__exit__(None,None,None)
            raise
        return self

    def stable(self):
        if self.error is not None:raise RuntimeError('Localization confirmation heartbeat failed') from self.error
        status=read_json(self.status);now=time.monotonic()
        age=now-status.get('updated_monotonic',0)
        return bool(status.get('token')==self.token and status.get('stable') and
            0<=age<=.5 and status.get('pose_age_s') is not None and age+status['pose_age_s']<=.5)

    def wait(self,spin,checkpoint=lambda:None,timeout=30):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            checkpoint()
            if self.stable():return
            spin()
        raise RuntimeError('AMCL estimate did not stabilize for 0.5 seconds')

    def __exit__(self,*_):
        self.stopped.set()
        if self.thread is not None:self.thread.join(timeout=2)
        try:
            if read_json(self.request).get('token')==self.token:self.request.unlink(missing_ok=True)
        finally:
            if self.lock is not None:self.lock.close();self.lock=None

class ConfirmationControl:
    """Scan-paced updates during confirmation, then ordinary freshness keepalive."""
    def __init__(self,cfg=None):
        self.tracker=PoseStability(cfg);self.cfg=self.tracker.cfg
        self.token=None;self.phase=None;self.confirming=False;self.confirmed=False
        self.automatic=False;self.lease_live=False;self.started=0.;self.initial_ns=0
        self.scan_ns=0;self.scan_at=-math.inf;self.odom_at=-math.inf
        self.pose_ns=0;self.pose_at=None;self.last_scan_requested=0
        self.await_pose_ns=None;self.requested_at=0.;self.forced_updates=0
        self.motion=MotionTransition(self.cfg)
        self.post_motion_pending=False;self.stop_source_ns=0

    def begin(self,token,phase,now,after_ns=0,automatic=False):
        self.token,self.phase=token,phase
        self.confirming=True;self.confirmed=False;self.automatic=automatic;self.started=now
        self.tracker.reset(after_ns);self.last_scan_requested=self.scan_ns;self.await_pose_ns=None
        self.forced_updates=0

    def request(self,data,now):
        live=(isinstance(data,dict) and isinstance(data.get('token'),str) and
              data.get('phase') in ('arrival','initialization') and
              type(data.get('after_ns',0)) is int and data.get('after_ns',0)>=0 and
              type(data.get('expires_monotonic')) in (int,float) and
              0<data['expires_monotonic']-now<=3.)
        self.lease_live=bool(live)
        if live and data['token']!=self.token:
            self.begin(data['token'],data['phase'],now,data.get('after_ns',0))
        elif not live and not self.automatic:
            if self.post_motion_pending:
                self.begin('stationary:'+str(self.stop_source_ns),'post_motion',now,
                           max(self.stop_source_ns,self.tracker.after_ns),automatic=True)
            else:self.confirming=False

    def initial_pose(self,stamp_ns,now):
        if stamp_ns<=0 or stamp_ns==self.initial_ns:return
        self.initial_ns=stamp_ns
        token=self.token if self.lease_live else 'initialpose:'+str(stamp_ns)
        self.begin(token,'initialization' if not self.lease_live else self.phase,now,stamp_ns,
                   automatic=not self.lease_live)

    def scan(self,stamp_ns,now):
        if stamp_ns>self.scan_ns:self.scan_ns,self.scan_at=stamp_ns,now

    def odom(self,now,x=None,y=None,yaw=None,stamp_ns=None):
        if x is None:
            self.odom_at=now;return
        if stamp_ns is None or stamp_ns<=self.motion.last_stamp:return
        if not all(math.isfinite(v) for v in (now,x,y,yaw)):return
        self.odom_at=now
        transition=self.motion.observe(stamp_ns,now,x,y,yaw)
        if transition=='moving':
            self.post_motion_pending=False;self.confirmed=False
            self.tracker.reset(max(self.tracker.after_ns,stamp_ns))
            if self.phase=='post_motion' and self.automatic:
                self.confirming=False;self.automatic=False
        elif transition=='stopped':
            self.post_motion_pending=True;self.stop_source_ns=stamp_ns
            if self.lease_live:
                self.begin(self.token,self.phase,now,max(stamp_ns,self.tracker.after_ns))
            else:
                self.begin('stationary:'+str(stamp_ns),'post_motion',now,
                           max(stamp_ns,self.tracker.after_ns),automatic=True)

    def pose(self,stamp_ns,now,x,y,yaw):
        if stamp_ns<=self.pose_ns:return
        self.pose_ns,self.pose_at=stamp_ns,now
        if self.confirming and self.tracker.observe(stamp_ns,now,x,y,yaw):
            self.confirmed=self.motion.state!='moving' and self.tracker.stable(now)
            if self.confirmed:
                self.post_motion_pending=False
                # An arrival caller can still be finishing its existing turn /
                # geometry checks. Keep fresh evidence until that scope exits.
                self.confirming=self.lease_live;self.automatic=False

    def request_due(self,now):
        limit=self.cfg['maximum_data_age_s']
        if now-self.scan_at>limit or now-self.odom_at>limit:return False
        if (self.confirming and self.scan_at<self.started) or self.scan_ns<=self.last_scan_requested:return False
        if self.await_pose_ns is not None and self.pose_ns<=self.await_pose_ns and now-self.requested_at<limit:return False
        return True

    def sent(self,now):
        self.last_scan_requested=self.scan_ns;self.await_pose_ns=self.pose_ns
        self.requested_at=now;self.forced_updates+=1

    def status(self,now):
        return dict(token=self.token,phase=self.phase,confirming=self.confirming,stable=self.confirmed,
                    updated_monotonic=now,initial_stamp_ns=self.initial_ns,
                    pose_age_s=None if self.pose_at is None else max(0.,now-self.pose_at),
                    forced_updates=self.forced_updates,estimates=len(self.tracker.history),
                    motion_state=self.motion.state,post_motion_pending=self.post_motion_pending)

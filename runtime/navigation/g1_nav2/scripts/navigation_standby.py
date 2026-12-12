#!/usr/bin/env python3
"""Own retained Nav2 processes and bounded, fenced standby/resume requests.

No hardware velocity publisher or goal lives here. A caller must stop its
hardware bridge before requesting standby. Incoming commands never arm motion.
"""
import argparse
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import time
import uuid

import rclpy
from rclpy.time import Time
from rclpy.executors import ExternalShutdownException
from rclpy.qos import QoSProfile,DurabilityPolicy,ReliabilityPolicy,qos_profile_sensor_data
from tf2_ros import Buffer,TransformListener
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import Odometry,OccupancyGrid,Path as NavPath
from std_msgs.msg import String
from nav2_msgs.srv import ManageLifecycleNodes
from localization_confirmation import PoseStability,atomic_json,read_json


def planar(p,q):
    values=(p.x,p.y,q.x,q.y,q.z,q.w)
    if not all(math.isfinite(v) for v in values) or not .9<=sum(v*v for v in values[2:])<=1.1:
        raise ValueError('Invalid planar pose')
    return dict(x=p.x,y=p.y,yaw=math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z)))


class Runtime:
    def __init__(self,args):
        self.args=args;self.token=args.token;self.mode='active';self.error=None;self.last_seq=None
        self.root=Path(args.state);self.root.mkdir(parents=True,exist_ok=True)
        self.paused=set();self.children={};self.streams={};self.latest={};self.counts={};self.clients={};self.last_status=0
        self.node=rclpy.create_node('guidebot_navigation_runtime')
        self.buffer=Buffer();self.listener=TransformListener(self.buffer,self.node)
        self.stability=PoseStability();self.subscriptions=[]
        for topic,cls,qos in [('/amcl_pose',PoseWithCovarianceStamped,QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL,reliability=ReliabilityPolicy.RELIABLE)),
            ('/guidebot/sensors/body_odom',Odometry,qos_profile_sensor_data),
            ('/scan',__import__('sensor_msgs.msg',fromlist=['LaserScan']).LaserScan,qos_profile_sensor_data),
            ('/global_costmap/costmap',OccupancyGrid,qos_profile_sensor_data),
            ('/local_costmap/costmap',OccupancyGrid,qos_profile_sensor_data),
            ('/guidebot/nav2/guard_status',String,10)]:
            self.subscriptions.append(self.node.create_subscription(cls,topic,lambda msg,t=topic:self.received(t,msg),qos))
        from action_msgs.srv import CancelGoal
        from action_msgs.msg import GoalStatusArray
        self.cancel_type=CancelGoal;self.cancel_clients={};self.action_status={}
        for action in ('navigate_to_pose','navigate_through_poses'):
            self.cancel_clients[action]=self.node.create_client(CancelGoal,'/'+action+'/_action/cancel_goal')
            self.subscriptions.append(self.node.create_subscription(GoalStatusArray,'/'+action+'/_action/status',
                lambda msg,a=action:self.action_status.update({a:([v.status for v in msg.status_list],time.monotonic())}),
                QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL)))
        self.capture_started=time.time()
        self.subscriptions.append(self.node.create_subscription(NavPath,'/plan',self.planned_path,1))
        self.initialpub=self.node.create_publisher(PoseWithCovarianceStamped,'/initialpose',10)
        self.flow(True)
        self.start('inputs',['python3','/work/scripts/mapping_inputs.py'])
        self.start('localization',['ros2','launch','/work/scripts/nav2_localization.launch.py','map:='+args.map])
        self.start('navigation',['ros2','launch','/work/scripts/nav2_speed04_guard_055_squeeze_07_turn.launch.py','guard:=false'])
        self.start_helpers()
        self.status(force=True)

    def planned_path(self,message):
        # Preserve the old capture_preview_goal observer without another process.
        if message.header.frame_id!='map' or len(message.poses)<2:return
        p,q=message.poses[-1].pose.position,message.poses[-1].pose.orientation
        try:planar(p,q)
        except ValueError:return
        atomic_json(self.root/'selected_goal.json',dict(receipt=time.time(),capture_started=self.capture_started,
            position=[p.x,p.y],orientation=[q.x,q.y,q.z,q.w],path_points=len(message.poses),frame='map'))

    def received(self,topic,msg):
        self.latest[topic]=(msg,time.monotonic());self.counts[topic]=self.counts.get(topic,0)+1
        if topic=='/amcl_pose':
            try:
                pose=planar(msg.pose.pose.position,msg.pose.pose.orientation)
                ns=msg.header.stamp.sec*10**9+msg.header.stamp.nanosec
                self.stability.observe(ns,time.monotonic(),pose['x'],pose['y'],pose['yaw'])
            except ValueError:pass

    def flow(self,enabled):
        atomic_json(self.args.flow_file,dict(token=self.token,enabled=enabled))

    def start(self,name,argv):
        if name in self.children:raise RuntimeError('Duplicate navigation child '+name)
        stream=(self.root/('resident-'+name+'.log')).open('a')
        try:self.children[name]=subprocess.Popen(argv,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
        except BaseException:stream.close();raise
        self.streams[name]=stream

    def wait_child(self,child,seconds):
        deadline=time.monotonic()+seconds
        while child.poll() is None and time.monotonic()<deadline:
            self.status();time.sleep(.03)
        return child.poll() is not None

    def stop(self,name):
        child=self.children.get(name)
        if child is None:return
        if child.poll() is None:
            if name in self.paused:
                os.killpg(child.pid,signal.SIGCONT);self.paused.discard(name)
            os.killpg(child.pid,signal.SIGINT)
            if not self.wait_child(child,5):
                os.killpg(child.pid,signal.SIGTERM)
                if not self.wait_child(child,3):raise RuntimeError('Navigation child did not stop: '+name)
        self.children.pop(name);self.streams.pop(name).close()

    def pause_helpers(self):
        for name in ['guard','updates','receiver']:
            child=self.children[name]
            if child.poll() is not None:raise RuntimeError('Navigation helper exited: '+name)
            os.killpg(child.pid,signal.SIGSTOP);self.paused.add(name)

    def start_helpers(self):
        if self.paused:
            for name in list(self.paused):
                os.killpg(self.children[name].pid,signal.SIGCONT)
                self.paused.remove(name)
            return
        self.start('receiver',['python3','/work/scripts/container_sensor_bridge.py','--socket',self.args.socket])
        self.start('updates',['python3','/work/scripts/maintain_motion_localization.py'])
        self.start('guard',['python3','/work/scripts/velocity_guard_turn4.py','--ros-args','--params-file','/work/config/nav2_speed04_guard_055_squeeze_07_turn.yaml'])

    def status(self,force=False):
        now=time.monotonic()
        if not force and now-self.last_status<.5:return
        atomic_json(self.root/'navigation_runtime_status.json',dict(token=self.token,mode=self.mode,error=self.error,
            map_id=Path(self.args.map).stem,updated_monotonic=now,pid=os.getpid(),counts=self.counts,
            children={k:dict(pid=v.pid,exit=v.poll(),paused=k in self.paused) for k,v in self.children.items()}))
        self.last_status=now

    def spin(self):
        rclpy.spin_once(self.node,timeout_sec=.02)
        self.status()
        for name,child in self.children.items():
            if child.poll() is not None:raise RuntimeError('Navigation child exited: '+name)

    def wait(self,predicate,timeout,reason):
        deadline=time.monotonic()+timeout
        while rclpy.ok() and time.monotonic()<deadline:
            if predicate():return
            self.spin()
        raise RuntimeError(reason)

    def manage(self,name,command):
        if name not in self.clients:self.clients[name]=self.node.create_client(ManageLifecycleNodes,'/lifecycle_manager_'+name+'/manage_nodes')
        client=self.clients[name]
        self.wait(client.service_is_ready,10,'Lifecycle service unavailable: '+name)
        msg=ManageLifecycleNodes.Request();msg.command=command
        future=client.call_async(msg)
        self.wait(future.done,20,'Lifecycle transition timeout: '+name)
        if future.exception() is not None or not future.result().success:raise RuntimeError('Lifecycle rejected: '+name)

    def manage_parallel(self,names,command):
        # Independent lifecycle managers share this ROS executor. Requests are
        # issued together; spin all futures here, never spin this node in threads.
        pending=[]
        for name in names:
            if name not in self.clients:self.clients[name]=self.node.create_client(ManageLifecycleNodes,'/lifecycle_manager_'+name+'/manage_nodes')
            client=self.clients[name]
            self.wait(client.service_is_ready,10,'Lifecycle service unavailable: '+name)
            msg=ManageLifecycleNodes.Request();msg.command=command
            pending.append((name,client.call_async(msg)))
        self.wait(lambda:all(f.done() for _,f in pending),20,'Lifecycle parallel transition timeout')
        for name,future in pending:
            if future.exception() is not None or not future.result().success:raise RuntimeError('Lifecycle rejected: '+name)

    def cancel_goals(self):
        pending=[];started=time.monotonic()
        for action,client in self.cancel_clients.items():
            self.wait(client.service_is_ready,5,'Cancel service unavailable: '+action)
            pending.append((action,client.call_async(self.cancel_type.Request())))
        self.wait(lambda:all(f.done() for _,f in pending),5,'Cancel requests did not complete')
        for action,future in pending:
            if future.exception() is not None or future.result().return_code != 0:raise RuntimeError('Cancel failed or rejected: '+action)
        # The server response is enough if it found no live goal. A canceling
        # goal requires a post-request terminal status, never a fixed sleep.
        waiting=[a for a,f in pending if f.result().goals_canceling]
        self.wait(lambda:all(a in self.action_status and self.action_status[a][1]>=started
            and not any(v in (1,2,3) for v in self.action_status[a][0]) for a in waiting),5,'A navigation goal remains active')
        return dict(canceled=True)

    def snapshot(self):
        tf=self.buffer.lookup_transform('map','base_link',Time());stamp=tf.header.stamp.sec+tf.header.stamp.nanosec/1e9
        age=self.node.get_clock().now().nanoseconds/1e9-stamp
        if not 0<=age<=.75:raise ValueError('Stale map transform')
        amcl,at=self.latest['/amcl_pose'];raw,rt=self.latest['/guidebot/sensors/body_odom']
        amcl_age=self.node.get_clock().now().nanoseconds/1e9-(amcl.header.stamp.sec+amcl.header.stamp.nanosec/1e9)
        if not 0<=amcl_age<=3 or time.monotonic()-rt>.5:raise ValueError('Stale AMCL/raw odometry')
        cov=list(amcl.pose.covariance)
        if len(cov)!=36 or not all(math.isfinite(v) for v in cov) or any(cov[i]<0 for i in (0,7,35)):raise ValueError('Invalid covariance')
        result=planar(tf.transform.translation,tf.transform.rotation)
        result.update(frame='map',age_s=age,stamp=stamp,covariance=cov)
        raw_pose=planar(raw.pose.pose.position,raw.pose.pose.orientation)
        raw_pose.update(frame=raw.header.frame_id,source_stamp=raw.header.stamp.sec+raw.header.stamp.nanosec/1e9)
        result['raw_odom']=raw_pose
        return result

    def fresh_snapshot(self):
        result=[]
        def ready():
            try:result[:]=[self.snapshot()];return True
            except Exception:
                # TF raises provider-specific exceptions; retry boundedly.
                return False
        self.wait(ready,8,'No fresh navigation snapshot')
        return result[0]

    def standby(self,request):
        if self.mode!='active' or request.get('bridge_stopped') is not True:raise ValueError('Standby requires active localization and a stopped hardware bridge')
        pose=self.fresh_snapshot();self.mode='parking';self.status(force=True)
        self.manage_parallel(['navigation_guard','localization_preview'],1)
        self.flow(False)
        self.pause_helpers()
        self.mode='standby';self.status(force=True)
        return dict(pose=pose)

    @contextmanager
    def resume_phase(self, phase):
        started = time.monotonic()
        error = None
        try:
            yield
        except Exception as exc:
            error = str(exc)
            raise
        finally:
            finished = time.monotonic()
            row = dict(seq=self.last_seq, phase=phase, started_monotonic=started,
                       finished_monotonic=finished, duration_s=round(finished-started, 3),
                       error=error)
            try:
                with (self.root / 'navigation_resume_history.jsonl').open('a') as out:
                    out.write(json.dumps(row, ensure_ascii=False) + '\n')
            except OSError as exc:
                self.node.get_logger().warning('Could not write navigation resume timing: '+str(exc))

    def restore_pose(self,pose):
        msg=PoseWithCovarianceStamped();msg.header.frame_id='map';msg.header.stamp=self.node.get_clock().now().to_msg()
        for key in ('x','y','yaw'):
            if type(pose.get(key)) not in (int,float) or not math.isfinite(pose[key]):raise ValueError('Invalid saved pose')
        msg.pose.pose.position.x=pose['x'];msg.pose.pose.position.y=pose['y']
        msg.pose.pose.orientation.z=math.sin(pose['yaw']/2);msg.pose.pose.orientation.w=math.cos(pose['yaw']/2)
        cov=list(pose['covariance'])
        if len(cov)!=36 or not all(math.isfinite(v) for v in cov) or any(cov[i]<0 for i in (0,7,35)):raise ValueError('Invalid saved covariance')
        cov[0]=max(cov[0],.04);cov[7]=max(cov[7],.04);cov[35]=max(cov[35],math.radians(5)**2)
        msg.pose.covariance=cov
        self.stability.reset(msg.header.stamp.sec*10**9+msg.header.stamp.nanosec)
        with self.resume_phase('publish_initial_pose'):
            self.wait(lambda:self.initialpub.get_subscription_count()>0,5,'AMCL is not listening')
            self.initialpub.publish(msg)
        with self.resume_phase('wait_stable_amcl'):
            self.wait(lambda:self.stability.stable(time.monotonic()),20,'New AMCL estimates did not stabilize for 0.5s')
        with self.resume_phase('validate_localization_snapshot'):
            self.fresh_snapshot()

    def resume(self,request):
        if self.mode!='standby':raise ValueError('Resume requires standby')
        pose=request['pose'];self.mode='resuming';self.status(force=True)
        before = dict(self.counts)
        with self.resume_phase('resume_sensor_flow'):
            self.flow(True)
            self.start_helpers()
        with self.resume_phase('wait_scan_and_guard'):
            self.wait(lambda: all(self.counts.get(topic, 0) > before.get(topic, 0)
                                 for topic in ('/scan', '/guidebot/nav2/guard_status')),
                      8, 'New scan/guard data missing')
        with self.resume_phase('activate_localization'):
            self.manage('localization_preview', 2)
        self.restore_pose(pose)
        before = dict(self.counts)
        with self.resume_phase('activate_navigation'):
            self.manage('navigation_guard', 2)
        with self.resume_phase('wait_fresh_costmaps'):
            self.wait(lambda: all(self.counts.get(topic, 0) > before.get(topic, 0)
                                 and time.monotonic()-self.latest[topic][1] <= .75
                                 for topic in ('/global_costmap/costmap', '/local_costmap/costmap')),
                      10, 'Fresh costmaps missing')
        self.mode = 'active'
        self.status(force=True)
        with self.resume_phase('final_pose_snapshot'):
            return dict(pose=self.fresh_snapshot(), estimate_stable=True)

    def command(self,request):
        if (request.get('token')!=self.token or type(request.get('expires_monotonic')) not in (int,float)
            or not 0<request['expires_monotonic']-time.monotonic()<=90):return
        seq=request.get('seq')
        if not isinstance(seq,str) or seq==self.last_seq:return
        self.last_seq=seq;started=time.monotonic();error=None;result={}
        try:
            op=request.get('op')
            if op=='standby':result=self.standby(request)
            elif op=='resume':result=self.resume(request)
            elif op=='cancel_goals' and self.mode in ('active','standby'):result=self.cancel_goals()
            elif op=='snapshot' and self.mode=='active':result=dict(pose=self.fresh_snapshot())
            else:raise ValueError('Invalid navigation runtime operation')
        except Exception as exc:
            error=type(exc).__name__+': '+str(exc)
            self.error=error;self.mode='fault';self.flow(False)
            for name in ['guard','updates','receiver']:self.stop(name)
        self.status(force=True)
        atomic_json(self.root/'navigation_runtime_result.json',dict(token=self.token,seq=seq,error=error,result=result,duration_s=time.monotonic()-started))

    def run(self):
        while rclpy.ok():
            rclpy.spin_once(self.node,timeout_sec=.1 if self.mode=='standby' else .02)
            self.status()
            for name,child in self.children.items():
                if child.poll() is not None:raise RuntimeError('Navigation child exited: '+name)
            self.command(read_json(self.root/'navigation_runtime_command.json'))

    def close(self):
        self.flow(False)
        for name in list(reversed(self.children)):
            try:self.stop(name)
            except Exception:
                child=self.children.get(name)
                if child is not None and child.poll() is None:os.killpg(child.pid,signal.SIGKILL)
        self.node.destroy_node()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--socket',required=True);parser.add_argument('--map',required=True)
    parser.add_argument('--state',default='/work/logs');parser.add_argument('--flow-file',required=True);parser.add_argument('--token',required=True)
    args=parser.parse_args();rclpy.init();runtime=None
    try:runtime=Runtime(args);runtime.run()
    except (KeyboardInterrupt,ExternalShutdownException):pass
    except Exception as error:
        if runtime is not None:
            runtime.error=type(error).__name__+': '+str(error);runtime.mode='fault';runtime.status(force=True)
        raise
    finally:
        if runtime is not None:runtime.close()
        if rclpy.ok():rclpy.shutdown()

if __name__=='__main__':main()

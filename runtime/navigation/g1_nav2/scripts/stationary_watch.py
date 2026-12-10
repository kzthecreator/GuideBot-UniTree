#!/usr/bin/env python3
"""Read only raw /dog_odom while Nav2 is stopped; never publishes motion."""
import argparse
import json
import math
import os
from pathlib import Path
import signal
import sys
import time

ROOT=next(p for p in Path(__file__).resolve().parents if (p/'GuideBot').is_dir())
sys.path.insert(0,str(ROOT))
from GuideBot.navigation.stationary import motion_check


def main():
    import rclpy
    from nav_msgs.msg import Odometry
    from rclpy.qos import QoSProfile,ReliabilityPolicy
    parser=argparse.ArgumentParser();parser.add_argument('--checkpoint',type=Path,required=True)
    args=parser.parse_args();snapshot=json.loads(args.checkpoint.read_text())
    output=args.checkpoint.with_name('stationary-status.json')
    reference=snapshot['raw_odom'];last=[0.];fault=[None];moved=[False];running=[True]
    source_clock=[reference['source_stamp']];motion=[None]
    def stop(*_):running[0]=False
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    rclpy.init();node=rclpy.create_node('guidebot_stationary_watch')
    def received(msg):
        p,q=msg.pose.pose.position,msg.pose.pose.orientation
        current=dict(x=p.x,y=p.y,yaw=math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z)))
        try:
            source=msg.header.stamp.sec+msg.header.stamp.nanosec/1e9
            if source<source_clock[0]-.1:raise ValueError('Raw odometry clock reset')
            if source<=source_clock[0]:return
            source_clock[0]=source;last[0]=time.monotonic()
            if not .9<=q.x*q.x+q.y*q.y+q.z*q.z+q.w*q.w<=1.1:raise ValueError('Invalid raw odometry quaternion')
            if msg.header.frame_id!=reference['frame']:raise ValueError('Raw odometry frame changed')
            result=motion_check(reference,current);motion[0]=result;moved[0]=moved[0] or result['moved']
        except ValueError as error:fault[0]=str(error)
    node.create_subscription(Odometry,'/dog_odom',received,
        QoSProfile(depth=1,reliability=ReliabilityPolicy.BEST_EFFORT))
    began=time.monotonic();previous=0.
    try:
        while running[0]:
            # Keep DDS discovery resident. A new atomic checkpoint starts a new
            # stationary epoch; movement/faults of the old travel epoch cannot
            # certify the new one. Read errors never erase a latched fault.
            try:
                replacement=json.loads(args.checkpoint.read_text())
                if replacement['id']!=snapshot['id']:
                    snapshot=replacement;reference=snapshot['raw_odom']
                    source_clock[0]=reference['source_stamp'];last[0]=0.
                    fault[0]=None;moved[0]=False;motion[0]=None
                    began=time.monotonic();previous=0.
            except (OSError,ValueError,KeyError):pass
            rclpy.spin_once(node,timeout_sec=.1);now=time.monotonic()
            if now-began>2 and (not last[0] or now-last[0]>1.):fault[0]=fault[0] or 'Raw odometry lost during stationary task'
            if now-previous>.25:
                data=dict(pid=os.getpid(),checkpoint_id=snapshot['id'],updated=time.time(),
                    ready=bool(last[0]),moved=moved[0],fault=fault[0],raw_age_s=now-last[0] if last[0] else None)
                if motion[0] is not None:data.update(distance_m=motion[0]['distance_m'],angle_rad=motion[0]['angle_rad'])
                tmp=output.with_suffix('.tmp');tmp.write_text(json.dumps(data));tmp.replace(output);previous=now
            # Sample only the newest odometry at 10Hz. A depth-one DDS reader
            # avoids Python deserializing the full native high-rate stream.
            time.sleep(.1)
    finally:node.destroy_node();rclpy.shutdown()

if __name__=='__main__':main()

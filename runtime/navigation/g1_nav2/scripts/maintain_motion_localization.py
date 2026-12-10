#!/usr/bin/env python3
"""Continuously request AMCL updates paced by fresh scans, even at rest.

Stability confirmation remains independent of update cadence. No velocity,
goal or initial pose is published. Legacy cadence arguments are ignored.
"""
import argparse
import json
import math
import time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import Odometry
from sensor_msgs.msg import LaserScan
from std_srvs.srv import Empty
from rclpy.qos import QoSProfile, DurabilityPolicy, qos_profile_sensor_data
from localization_confirmation import ConfirmationControl,REQUEST,STATUS,read_json,atomic_json


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--duration',type=float,default=0)
    parser.add_argument('--max-age',type=float,default=2.0,help='Ignored compatibility option; updates follow scans')
    parser.add_argument('--min-interval',type=float,default=1.0,help='Ignored compatibility option; updates follow scans')
    args=parser.parse_args()
    rclpy.init();node=rclpy.create_node('guidebot_motion_localization_updates')
    control=ConfirmationControl();pending=None;last_request=-math.inf;last_status=-math.inf
    count=0;reported=None

    def stamp(header):return header.stamp.sec*10**9+header.stamp.nanosec
    def fresh(header,limit):
        age=(node.get_clock().now().nanoseconds-stamp(header))/1e9
        return -.1<=age<=limit
    def odom(msg):
        if msg.header.frame_id=='odom' and msg.child_frame_id=='base_link' and fresh(msg.header,.5):
            p,q=msg.pose.pose.position,msg.pose.pose.orientation
            if not all(math.isfinite(v) for v in (p.x,p.y,q.x,q.y,q.z,q.w)):return
            if not .9<=q.x*q.x+q.y*q.y+q.z*q.z+q.w*q.w<=1.1:return
            yaw=math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))
            control.odom(time.monotonic(),p.x,p.y,yaw,stamp(msg.header))
    def scan(msg):
        if msg.header.frame_id=='base_link' and fresh(msg.header,.5) and any(
                math.isfinite(r) and msg.range_min<=r<=msg.range_max for r in msg.ranges):
            control.scan(stamp(msg.header),time.monotonic())
    def pose(msg):
        if msg.header.frame_id!='map' or not fresh(msg.header,control.cfg['maximum_data_age_s']):return
        p,q=msg.pose.pose.position,msg.pose.pose.orientation
        if not all(math.isfinite(v) for v in (p.x,p.y,q.x,q.y,q.z,q.w)):return
        if not .9<=q.x*q.x+q.y*q.y+q.z*q.z+q.w*q.w<=1.1:return
        yaw=math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))
        control.pose(stamp(msg.header),time.monotonic(),p.x,p.y,yaw)
    def initial(msg):
        if msg.header.frame_id!='map' or not fresh(msg.header,1.):return
        p,q=msg.pose.pose.position,msg.pose.pose.orientation
        if not all(math.isfinite(v) for v in (p.x,p.y,q.x,q.y,q.z,q.w)):return
        if not .9<=q.x*q.x+q.y*q.y+q.z*q.z+q.w*q.w<=1.1:return
        now=time.monotonic()
        control.request(read_json(REQUEST),now)
        control.initial_pose(stamp(msg.header),now)

    subs=[node.create_subscription(Odometry,'/odom',odom,qos_profile_sensor_data),
          node.create_subscription(LaserScan,'/scan',scan,qos_profile_sensor_data),
          node.create_subscription(PoseWithCovarianceStamped,'/amcl_pose',pose,
              QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL)),
          node.create_subscription(PoseWithCovarianceStamped,'/initialpose',initial,10)]
    client=node.create_client(Empty,'/request_nomotion_update')
    end=time.monotonic()+args.duration if args.duration>0 else math.inf
    try:
        while rclpy.ok() and time.monotonic()<end:
            rclpy.spin_once(node,timeout_sec=.02);now=time.monotonic()
            control.request(read_json(REQUEST),now)
            state=(control.token,control.confirming,control.confirmed,control.motion.state)
            changed=state!=reported
            if changed:
                reported=state
                if control.token is not None:node.get_logger().info('AMCL confirmation '+json.dumps(control.status(now)))
            period=.1 if control.confirming or control.lease_live else 1.
            if changed or now-last_status>=period:
                atomic_json(STATUS,control.status(now));last_status=now
            if pending is not None:
                if pending.done():
                    if pending.exception():node.get_logger().error('AMCL forced update failed')
                    else:count+=1
                    pending=None
                elif now-last_request>2:
                    node.get_logger().error('AMCL forced update timeout');pending=None
                continue
            if control.request_due(now) and client.service_is_ready():
                pending=client.call_async(Empty.Request());last_request=now
                control.sent(now)
    except KeyboardInterrupt:pass
    finally:
        atomic_json(STATUS,dict(control.status(time.monotonic()),confirming=False,stable=False,stopped=True))
        print(json.dumps(dict(forced_updates=count,stopped=True)),flush=True)
        node.destroy_node()
        if rclpy.ok():rclpy.shutdown()

if __name__=='__main__':main()

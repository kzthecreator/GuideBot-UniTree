#!/usr/bin/env python3
"""Fresh map/base_link pose on demand; never publishes localization or goals."""
import argparse
import json
import math
import time
import rclpy
from rclpy.time import Time
from tf2_ros import Buffer, TransformListener, TransformException


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--snapshot', action='store_true')
    parser.add_argument('--check-footprint', action='store_true')
    args = parser.parse_args()
    rclpy.init();node=rclpy.create_node('guidebot_record_current_pose')
    buffer=Buffer();listener=TransformListener(buffer,node)
    latest={}
    if args.check_footprint:
        import numpy as np
        from drift_recovery0704 import RecoveryField, RecoverySearch
        from nav_msgs.msg import OccupancyGrid
        from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
        node.create_subscription(
            OccupancyGrid, '/map', lambda msg: latest.update(map=msg),
            QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                       reliability=ReliabilityPolicy.RELIABLE))
    if args.snapshot:
        from geometry_msgs.msg import PoseWithCovarianceStamped
        from nav_msgs.msg import Odometry
        from rclpy.qos import QoSProfile,DurabilityPolicy,ReliabilityPolicy,qos_profile_sensor_data
        node.create_subscription(PoseWithCovarianceStamped,'/amcl_pose',lambda msg:latest.update(amcl=(msg,time.monotonic())),
            QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL,reliability=ReliabilityPolicy.RELIABLE))
        node.create_subscription(Odometry,'/guidebot/sensors/body_odom',lambda msg:latest.update(raw=(msg,time.monotonic())),qos_profile_sensor_data)
    try:
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            rclpy.spin_once(node,timeout_sec=.05)
            try:pose=buffer.lookup_transform('map','base_link',Time())
            except TransformException:continue
            stamp=pose.header.stamp.sec+pose.header.stamp.nanosec/1e9
            age=node.get_clock().now().nanoseconds/1e9-stamp
            if not 0<=age<=.75:continue
            p,q=pose.transform.translation,pose.transform.rotation
            if not all(math.isfinite(v) for v in (p.x,p.y,q.x,q.y,q.z,q.w)):continue
            if not .9<=q.x*q.x+q.y*q.y+q.z*q.z+q.w*q.w<=1.1:continue
            yaw=math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))
            result=dict(x=p.x,y=p.y,yaw=yaw,frame='map',age_s=age)
            if args.snapshot:
                if 'amcl' not in latest or 'raw' not in latest:continue
                amcl,at=latest['amcl'];raw,rt=latest['raw']
                if time.monotonic()-rt>.5:continue
                amcl_stamp=amcl.header.stamp.sec+amcl.header.stamp.nanosec/1e9
                if not 0<=node.get_clock().now().nanoseconds/1e9-amcl_stamp<=3.:continue
                cov=list(amcl.pose.covariance)
                if not all(math.isfinite(v) for v in cov) or any(cov[i]<0 for i in (0,7,35)):continue
                rp,rq=raw.pose.pose.position,raw.pose.pose.orientation
                if not all(math.isfinite(v) for v in (rp.x,rp.y,rq.x,rq.y,rq.z,rq.w)):continue
                if not .9<=rq.x*rq.x+rq.y*rq.y+rq.z*rq.z+rq.w*rq.w<=1.1:continue
                result.update(covariance=cov,stamp=stamp,raw_odom=dict(x=rp.x,y=rp.y,
                    yaw=math.atan2(2*(rq.w*rq.z+rq.x*rq.y),1-2*(rq.y*rq.y+rq.z*rq.z)),frame=raw.header.frame_id,
                    source_stamp=raw.header.stamp.sec+raw.header.stamp.nanosec/1e9))
            if args.check_footprint:
                grid = latest.get('map')
                if grid is None or grid.header.frame_id != 'map':
                    continue
                search = RecoverySearch(RecoveryField(grid))
                result['footprint_clear'] = bool(search.footprint_clear(np.asarray([[p.x, p.y, yaw]]))[0])
            print(json.dumps(result))
            return
        raise RuntimeError('没有新鲜的map→base_link定位；请先在RViz设置并确认定位')
    finally:
        node.destroy_node();rclpy.shutdown()

if __name__=='__main__':main()

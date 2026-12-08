#!/usr/bin/env python3
"""Keep AMCL publishing while the robot moves slowly; no motion output.

The stationary maintainer only requests no-motion updates when odometry is
still. During slow walking (G1 in-place turns measure ~2 deg/s) AMCL's
update_min_d/a triggers can be more than 5s apart, so /amcl_pose goes stale,
the bridge interlock zeroes the output and the tour aborts with
localization_ns_stale. This helper calls the existing
/request_nomotion_update service whenever /amcl_pose is older than --max-age,
as long as scan and odom are fresh. It publishes no velocity.
"""
import argparse
from collections import deque
import json
import math
import time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import Odometry
from sensor_msgs.msg import LaserScan
from std_srvs.srv import Empty
from rclpy.qos import QoSProfile, DurabilityPolicy, qos_profile_sensor_data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--duration', type=float, default=0)
    parser.add_argument('--max-age', type=float, default=2.0)
    parser.add_argument('--min-interval', type=float, default=1.0)
    args = parser.parse_args()
    rclpy.init()
    node = rclpy.create_node('guidebot_motion_localization_updates')
    latest = {'odom': 0., 'scan': 0., 'pose': False, 'pose_stamp': 0.}
    pending = None
    last_request = 0.
    count = 0

    def fresh(header, limit):
        age = (node.get_clock().now().nanoseconds
               - header.stamp.sec*10**9 - header.stamp.nanosec)/1e9
        return -.1 <= age <= limit

    def odom(msg):
        if msg.header.frame_id != 'odom' or msg.child_frame_id != 'base_link':
            return
        if fresh(msg.header, .5):
            latest['odom'] = time.monotonic()

    def scan(msg):
        if msg.header.frame_id != 'base_link' or not fresh(msg.header, .5):
            return
        if any(math.isfinite(r) and msg.range_min <= r <= msg.range_max for r in msg.ranges):
            latest['scan'] = time.monotonic()

    def pose(msg):
        if msg.header.frame_id == 'map' and msg.header.stamp.sec > 0:
            latest['pose'] = True
            latest['pose_stamp'] = time.monotonic()

    subs = [node.create_subscription(Odometry, '/odom', odom, qos_profile_sensor_data),
            node.create_subscription(LaserScan, '/scan', scan, qos_profile_sensor_data),
            node.create_subscription(PoseWithCovarianceStamped, '/amcl_pose', pose,
                QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))]
    client = node.create_client(Empty, '/request_nomotion_update')
    end = time.monotonic()+args.duration if args.duration > 0 else float('inf')
    try:
        while rclpy.ok() and time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=.05)
            now = time.monotonic()
            if pending is not None:
                if pending.done():
                    if pending.exception():
                        node.get_logger().error('AMCL forced update failed')
                    else:
                        count += 1
                        if count == 1 or count % 10 == 0:
                            print(json.dumps(dict(forced_updates=count)), flush=True)
                    pending = None
                elif now-last_request > 2:
                    node.get_logger().error('AMCL forced update timeout')
                    pending = None
                continue
            age = now-latest['pose_stamp'] if latest['pose'] else math.inf
            if (age >= args.max_age and now-latest['odom'] <= .5
                    and now-latest['scan'] <= .5 and now-last_request >= args.min_interval
                    and client.service_is_ready()):
                pending = client.call_async(Empty.Request())
                last_request = now
    except KeyboardInterrupt:
        pass
    finally:
        print(json.dumps(dict(forced_updates=count, stopped=True)), flush=True)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()

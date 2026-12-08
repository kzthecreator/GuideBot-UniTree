#!/usr/bin/env python3
"""Print the current AMCL map pose as one JSON line; exits 1 if unset.

Read-only: subscribes /amcl_pose (transient local) and never publishes.
"""
import json
import math
import sys
import time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from rclpy.qos import DurabilityPolicy, QoSProfile


def main():
    rclpy.init()
    node = rclpy.create_node('guidebot_read_amcl_pose')
    got = []

    def pose(msg):
        got.append(msg)

    node.create_subscription(PoseWithCovarianceStamped, '/amcl_pose', pose,
                             QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    end = time.monotonic() + 6
    while time.monotonic() < end and not got and rclpy.ok():
        rclpy.spin_once(node, timeout_sec=.05)
    if not got:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
        sys.exit(1)
    p = got[-1].pose.pose
    yaw = math.atan2(2. * (p.orientation.w * p.orientation.z
                           + p.orientation.x * p.orientation.y),
                     1. - 2. * (p.orientation.y ** 2 + p.orientation.z ** 2))
    print(json.dumps(dict(x=p.position.x, y=p.position.y, yaw=yaw)))
    node.destroy_node()
    if rclpy.ok():
        rclpy.shutdown()


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Publish one map-frame initial pose and require fresh AMCL + TF feedback."""
import argparse
import json
import math
import time


def main():
    import rclpy
    from geometry_msgs.msg import PoseWithCovarianceStamped
    from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
    from rclpy.time import Time
    from tf2_ros import Buffer, TransformListener, TransformException
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('x', 'y', 'yaw'):
        parser.add_argument('--'+name, type=float, required=True)
    args = parser.parse_args()
    if not all(math.isfinite(v) for v in (args.x, args.y, args.yaw)):
        raise ValueError('Initial pose must be finite')
    rclpy.init()
    node = rclpy.create_node('guidebot_initialize_pose')
    buffer = Buffer(); listener = TransformListener(buffer, node)
    feedback = []
    def received(message):
        feedback.append(message)
    subscription = node.create_subscription(PoseWithCovarianceStamped, '/amcl_pose', received,
        QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                   reliability=ReliabilityPolicy.RELIABLE))
    publisher = node.create_publisher(PoseWithCovarianceStamped, '/initialpose',
        QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                   reliability=ReliabilityPolicy.RELIABLE))
    try:
        deadline = time.monotonic()+10
        while publisher.get_subscription_count() == 0:
            if time.monotonic() >= deadline:
                raise RuntimeError('AMCL尚未订阅initialpose；未设置初始位置')
            rclpy.spin_once(node, timeout_sec=.1)
        message = PoseWithCovarianceStamped()
        message.header.frame_id = 'map'
        message.header.stamp = node.get_clock().now().to_msg()
        message.pose.pose.position.x = args.x; message.pose.pose.position.y = args.y
        message.pose.pose.orientation.z = math.sin(args.yaw/2)
        message.pose.pose.orientation.w = math.cos(args.yaw/2)
        message.pose.covariance[0] = message.pose.covariance[7] = .25
        message.pose.covariance[35] = math.radians(15)**2
        sent = message.header.stamp.sec + message.header.stamp.nanosec/1e9
        feedback.clear()
        publisher.publish(message)
        deadline = time.monotonic()+20
        while time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=.1)
            if not any(m.header.frame_id == 'map' and
                       m.header.stamp.sec + m.header.stamp.nanosec/1e9 >= sent for m in feedback):
                continue
            try:
                transform = buffer.lookup_transform('map', 'base_link', Time())
            except TransformException:
                continue
            stamp = transform.header.stamp.sec + transform.header.stamp.nanosec/1e9
            age = node.get_clock().now().nanoseconds/1e9-stamp
            if 0 <= age <= .75 and stamp >= sent:
                print(json.dumps(dict(initial_pose_sent=True, amcl_feedback=True, tf_age_s=age)))
                return
        raise RuntimeError('已发送初始位置，但未收到新鲜AMCL及TF反馈；请检查激光和定位')
    finally:
        node.destroy_node(); rclpy.shutdown()


if __name__ == '__main__':
    main()

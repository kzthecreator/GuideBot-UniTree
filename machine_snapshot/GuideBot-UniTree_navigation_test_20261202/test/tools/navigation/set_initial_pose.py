#!/usr/bin/env python3
"""Publish an explicitly supplied initial map pose; never commands motion."""
import argparse
import math
import time
import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('x',type=float)
    parser.add_argument('y',type=float)
    parser.add_argument('yaw',type=float,help='Heading in radians')
    args=parser.parse_args()
    if not all(math.isfinite(v) for v in (args.x,args.y,args.yaw)):
        parser.error('Pose must be finite')
    rclpy.init()
    node=rclpy.create_node('guidebot_explicit_initial_pose')
    pub=node.create_publisher(PoseWithCovarianceStamped,'/initialpose',10)
    end=time.monotonic()+12
    while pub.get_subscription_count()<1 and time.monotonic()<end:
        rclpy.spin_once(node,timeout_sec=.05)
    if pub.get_subscription_count()<1:
        raise RuntimeError('AMCL initialpose subscriber unavailable')
    msg=PoseWithCovarianceStamped()
    msg.header.frame_id='map'
    msg.header.stamp=node.get_clock().now().to_msg()
    msg.pose.pose.position.x,msg.pose.pose.position.y=args.x,args.y
    msg.pose.pose.orientation.z,msg.pose.pose.orientation.w=math.sin(args.yaw/2),math.cos(args.yaw/2)
    msg.pose.covariance[0]=msg.pose.covariance[7]=.25
    msg.pose.covariance[35]=math.radians(15)**2
    pub.publish(msg)
    end=time.monotonic()+1
    while time.monotonic()<end:
        rclpy.spin_once(node,timeout_sec=.05)
    print('Published supplied initial pose: %.3f %.3f %.3frad' % (args.x,args.y,args.yaw),flush=True)
    node.destroy_node()
    rclpy.shutdown()


if __name__=='__main__':
    main()

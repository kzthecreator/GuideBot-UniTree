#!/usr/bin/env python3
"""Fresh map/base_link pose on demand; never publishes localization or goals."""
import json
import math
import time
import rclpy
from rclpy.time import Time
from tf2_ros import Buffer, TransformListener, TransformException


def main():
    rclpy.init();node=rclpy.create_node('guidebot_record_current_pose')
    buffer=Buffer();listener=TransformListener(buffer,node)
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
            print(json.dumps(dict(x=p.x,y=p.y,yaw=yaw,frame='map',age_s=age)))
            return
        raise RuntimeError('没有新鲜的map→base_link定位；请先在RViz设置并确认定位')
    finally:
        node.destroy_node();rclpy.shutdown()

if __name__=='__main__':main()

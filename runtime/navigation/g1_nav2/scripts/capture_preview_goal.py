#!/usr/bin/env python3
"""Capture the endpoint of a new RViz-planned path. Subscriptions only."""
import json
import argparse
import math
import os
from pathlib import Path
import time
import rclpy
from nav_msgs.msg import Path as NavPath


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--continuous',action='store_true')
    parser.add_argument('--duration',type=float,default=180)
    args=parser.parse_args()
    rclpy.init()
    node = rclpy.create_node('guidebot_capture_selected_goal')
    captured = []
    output = Path('/work/logs/selected_goal.json')
    started = time.time()
    def receive(message):
        if message.header.frame_id!='map' or len(message.poses)<2:
            return
        pose = message.poses[-1].pose
        p, q = pose.position, pose.orientation
        values = [p.x, p.y, q.x, q.y, q.z, q.w]
        if not all(math.isfinite(v) for v in values) or not .9<sum(v*v for v in values[2:])<1.1:
            return
        result = dict(receipt=time.time(), capture_started=started,
            position=[p.x, p.y], orientation=[q.x, q.y, q.z, q.w],
            path_points=len(message.poses), frame='map')
        temporary = str(output)+'.tmp'
        Path(temporary).write_text(json.dumps(result))
        os.replace(temporary, output)
        captured.append(result)
    subscription = node.create_subscription(NavPath, '/plan', receive, 1)
    try:
        end = time.monotonic()+args.duration if args.duration>0 else math.inf
        while (args.continuous or not captured) and time.monotonic()<end:
            rclpy.spin_once(node, timeout_sec=.1)
        if not captured:
            raise RuntimeError('No new valid path received; goal may be unreachable')
        print(json.dumps(captured[-1]), flush=True)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__=='__main__':
    main()

#!/usr/bin/env python3
"""Cancel Nav2 goals and inspect terminal status; never publishes hardware requests."""
import json
import time
import rclpy
from action_msgs.srv import CancelGoal
from action_msgs.msg import GoalStatusArray
from rclpy.qos import QoSProfile,DurabilityPolicy


def main():
    rclpy.init()
    node=rclpy.create_node('guidebot_cancel_preview_goals')
    statuses={}
    subscriptions=[]
    for name in ('navigate_to_pose','navigate_through_poses'):
        subscriptions.append(node.create_subscription(GoalStatusArray,'/'+name+'/_action/status',
            lambda msg,key=name:statuses.update({key:[s.status for s in msg.status_list]}),
            QoSProfile(depth=1,durability=DurabilityPolicy.TRANSIENT_LOCAL)))
        client=node.create_client(CancelGoal,'/'+name+'/_action/cancel_goal')
        if not client.wait_for_service(timeout_sec=3):
            raise RuntimeError('Cancel service unavailable: '+name)
        future=client.call_async(CancelGoal.Request())
        rclpy.spin_until_future_complete(node,future,timeout_sec=3)
        if not future.done() or future.exception():
            raise RuntimeError('Cancel request failed: '+name)
        print(json.dumps(dict(action=name,return_code=future.result().return_code,
            canceling=len(future.result().goals_canceling))),flush=True)
    deadline=time.monotonic()+2
    while time.monotonic()<deadline:
        rclpy.spin_once(node,timeout_sec=.05)
    print(json.dumps(dict(statuses=statuses)),flush=True)
    if any(status in (1,2,3) for entries in statuses.values() for status in entries):
        raise RuntimeError('A navigation goal is still active or canceling')
    node.destroy_node()
    rclpy.shutdown()


if __name__=='__main__':
    main()

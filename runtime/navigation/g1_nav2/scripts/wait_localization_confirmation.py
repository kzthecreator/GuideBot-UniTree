#!/usr/bin/env python3
"""Wait for stable existing localization without publishing another initial pose."""
import json
from localization_confirmation import ConfirmationLease


def main():
    import rclpy
    rclpy.init();node=rclpy.create_node('guidebot_verify_existing_localization')
    try:
        with ConfirmationLease('initialization') as confirmation:
            confirmation.wait(lambda:rclpy.spin_once(node,timeout_sec=.02),timeout=20)
            print(json.dumps(dict(estimate_stable=True,initial_pose_sent=False)))
    finally:node.destroy_node();rclpy.shutdown()

if __name__=='__main__':main()

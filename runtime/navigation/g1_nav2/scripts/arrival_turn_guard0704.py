#!/usr/bin/env python3
"""Run the unchanged velocity guard on private rotation topics, owned by the tour."""
import os
import rclpy
from velocity_guard_turn4 import VelocityGuard


def main():
    rclpy.init()
    parent = os.getppid()
    node = VelocityGuard()
    def check_parent():
        if os.getppid() != parent and rclpy.ok():
            rclpy.shutdown()
    timer = node.create_timer(.2, check_parent)
    try:
        rclpy.spin(node)
    finally:
        timer.cancel()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()

"""Continuously refresh a rolling approach estimate; requests never start a scan window."""
import argparse
import json
import os
from pathlib import Path
import time

import crowd_heading2 as legacy
from crowd_heading03 import CrowdLocator03
from crowd_cache04 import CrowdCache


def pose(locator, parent, child, stamp):
    transform = locator.tf_buffer.lookup_transform(parent, child, stamp)
    position = transform.transform.translation
    return position.x, position.y, legacy.yaw_of(transform.transform.rotation)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', required=True)
    parser.add_argument('--result', required=True)
    parser.add_argument('--duration', type=float, default=7200.)
    arguments = parser.parse_args()
    settings = argparse.Namespace(range_min=.6, range_max=5., residual_m=.2,
        min_points=5, gap=legacy.math.radians(10.), jump_m=.3, max_span_deg=90.,
        group_deg=legacy.math.radians(35.), standoff=.4)
    legacy.rclpy.init()
    node = legacy.rclpy.create_node('guidebot_crowd_heading04')
    locator = CrowdLocator03(node)
    cache = CrowdCache()
    parent = os.getppid()
    started = time.monotonic()
    processed = -1
    sequence = 0
    last_write = 0.
    try:
        while legacy.rclpy.ok() and os.getppid() == parent:
            legacy.rclpy.spin_once(node, timeout_sec=.03)
            if arguments.duration and time.monotonic()-started >= arguments.duration:
                break
            try:
                request = json.loads(Path(arguments.request).read_text())
                sequence = max(sequence, int(request['seq']))
            except (OSError, ValueError, TypeError, KeyError):
                pass
            if processed != locator.scan_count and locator.scan is not None:
                processed = locator.scan_count
                stamp = legacy.Time.from_msg(locator.scan.header.stamp)
                observed = time.time()
                try:
                    odom = pose(locator, 'odom', 'base_link', stamp)
                    correction = pose(locator, 'map', 'odom', stamp)
                    frame = locator.frame(settings)
                except Exception:
                    odom, correction, frame = None, None, None
                cache.add(observed, frame, odom, correction)
                locator.observations.clear()
            if sequence and time.monotonic()-last_write >= .05:
                try:
                    odom = pose(locator, 'odom', 'base_link', legacy.Time())
                except Exception:
                    odom = None
                result = cache.snapshot(time.time(), odom)
                legacy.write_json(Path(arguments.result), dict(result, seq=sequence))
                last_write = time.monotonic()
    finally:
        node.destroy_node()
        if legacy.rclpy.ok():
            legacy.rclpy.shutdown()


if __name__ == '__main__':
    main()

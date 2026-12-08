#!/usr/bin/env python3
"""Continuous in-motion scan-to-map correction (new file, 0703).

The G1 body odometry under-reports travel, so while the tour is walking the
map-frame laser drifts off the walls; the existing helpers only reseed AMCL at
stations. This node closes that loop: every few seconds, while odom shows
translation, it fits the latest scan in a narrow window around the current
AMCL pose, confirms the same map->odom correction on two later scans through
odom propagation, then reseeds AMCL via /initialpose with the same tight
covariance as the station helper. It never commands motion and never stops
the robot.
"""
import argparse
import json
import math
import os
import time

import rclpy
from rclpy.time import Time

from station_relocalization import Relocalizer, wrap, yaw_of


def compose(first, second):
    cosine, sine = math.cos(first[2]), math.sin(first[2])
    return (first[0]+cosine*second[0]-sine*second[1],
            first[1]+sine*second[0]+cosine*second[1], first[2]+second[2])


def inverse(pose):
    cosine, sine = math.cos(pose[2]), math.sin(pose[2])
    return (-cosine*pose[0]-sine*pose[1], sine*pose[0]-cosine*pose[1], -pose[2])


class MotionRelocalizer(Relocalizer):
    def moving(self, min_speed=.06, max_yaw_rate=.45):
        if not self.odom or time.monotonic()-self.odom[-1][0] > .5:
            return False
        newest = self.odom[-1]
        older = [row for row in self.odom if newest[0]-row[0] >= .8]
        if not older:
            return False
        base = older[-1]
        dt = newest[0]-base[0]
        if dt <= 0:
            return False
        speed = math.hypot(newest[1]-base[1], newest[2]-base[2])/dt
        yaw_rate = abs(wrap(newest[3]-base[3]))/dt
        return speed >= min_speed and yaw_rate <= max_yaw_rate

    def capture(self):
        inputs = self.scan_inputs()
        if inputs is None:
            return None
        grid, scan, points, ranges = inputs
        try:
            stamp = Time.from_msg(scan.header.stamp)
            map_pose = self.tf_buffer.lookup_transform('map', 'base_link', stamp)
            odom_pose = self.tf_buffer.lookup_transform('odom', 'base_link', stamp)
        except Exception:
            return None

        def planar(transform):
            position = transform.transform.translation
            return (position.x, position.y, yaw_of(transform.transform.rotation))

        return dict(grid=grid, points=points, pose=planar(map_pose),
                    odom=planar(odom_pose),
                    stamp=(scan.header.stamp.sec, scan.header.stamp.nanosec))

    def capture_after(self, previous, seconds=1.2):
        deadline = time.monotonic()+seconds
        while time.monotonic() < deadline:
            rclpy.spin_once(self.node, timeout_sec=.02)
            captured = self.capture()
            if captured is not None and captured['stamp'] != previous:
                return captured
        return None

    def attempt(self):
        result = dict(applied=False, reason='', profile='motion0703')
        if not self.moving():
            return dict(result, reason='not_moving')
        first = self.capture()
        if first is None:
            return dict(result, reason='fresh_scan_tf_unavailable')
        field = self.map_field(first['grid'])
        baseline = self.score(field, first['points'], first['pose'])
        found = self.search(field, first['points'], first['pose'], 1.0, math.radians(10.))
        if found['boundary']:
            wider = self.search(field, first['points'], first['pose'], 1.4,
                                math.radians(15.))
            if not wider['boundary'] or wider['score'] < found['score']:
                found = wider
        delta = (found['x']-first['pose'][0], found['y']-first['pose'][1],
                 wrap(found['yaw']-first['pose'][2]))
        gain = (baseline[0]-found['score'])/max(baseline[0], 1e-9)
        result.update(score_before=baseline[0], score_after=found['score'],
                      inliers=found['inliers'], unknown=found['unmatched'],
                      gain=gain, delta=[round(value, 4) for value in delta],
                      from_=list(first['pose']))
        if found['boundary']:
            return dict(result, reason='search_boundary')
        if math.hypot(delta[0], delta[1]) > 1.3:
            return dict(result, reason='correction_too_large')
        if math.hypot(delta[0], delta[1]) < .12 and abs(delta[2]) < math.radians(3.):
            return dict(result, reason='correction_too_small')
        if gain < .22:
            return dict(result, reason='weak_gain')
        if found['score'] > 1.35 or found['inliers'] < .87 or found['unmatched'] > .07:
            return dict(result, reason='match_not_strong')
        candidate = (found['x'], found['y'], found['yaw'])
        corrected_odom = compose(candidate, inverse(first['odom']))
        confirmations, last, passing = [], first, 0
        for _ in range(3):
            current = self.capture_after(last['stamp'])
            if current is None or current['grid'] is not first['grid']:
                return dict(result, reason='confirmation_scan_unavailable',
                            confirmations=confirmations)
            predicted = compose(corrected_odom, current['odom'])
            score, inliers, unknown = self.score(field, current['points'], predicted)
            good = score <= 1.55 and inliers >= .84 and unknown <= .08
            passing += int(good)
            confirmations.append(dict(score=score, inliers=inliers,
                                      unknown=unknown, ok=good))
            last = current
        if passing < 2:
            return dict(result, reason='confirmation_disagrees',
                        confirmations=confirmations)
        if not self.moving():
            return dict(result, reason='motion_stopped_before_apply',
                        confirmations=confirmations)
        if not self.odom or time.monotonic()-self.odom[-1][0] > .3:
            return dict(result, reason='odom_stale_before_apply',
                        confirmations=confirmations)
        newest = self.odom[-1]
        target = compose(corrected_odom, (newest[1], newest[2], newest[3]))
        if not self.publish(target):
            return dict(result, reason='initialpose_unavailable',
                        confirmations=confirmations)
        result.update(applied=True, pose=[round(value, 4) for value in target],
                      confirmations=confirmations, reason='applied_in_motion')
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--interval', type=float, default=2.0)
    parser.add_argument('--min-apply-interval', type=float, default=3.0)
    parser.add_argument('--duration', type=float, default=0)
    args = parser.parse_args()
    rclpy.init()
    node = rclpy.create_node('guidebot_motion_relocalization0703')
    locator = MotionRelocalizer(node)
    parent = os.getppid()
    started = time.monotonic()
    last_try = 0.
    last_apply = -math.inf
    applied = 0
    quiet_reasons = {'not_moving', 'correction_too_small', 'fresh_scan_tf_unavailable'}
    try:
        while rclpy.ok() and os.getppid() == parent:
            rclpy.spin_once(node, timeout_sec=.03)
            now = time.monotonic()
            if args.duration and now-started >= args.duration:
                break
            if now-last_try < args.interval:
                continue
            last_try = now
            if now-last_apply < args.min_apply_interval:
                continue
            result = locator.attempt()
            if result.get('applied'):
                last_apply = time.monotonic()
                applied += 1
                result['applied_count'] = applied
            if result.get('reason') not in quiet_reasons:
                print(json.dumps(dict(time=round(time.time(), 3), **result),
                                 default=str), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()

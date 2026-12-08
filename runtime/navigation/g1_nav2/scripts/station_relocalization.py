#!/usr/bin/env python3
"""Bounded stationary scan-to-map relocalization (new file; never commands motion).

Two uses:
  --once [--dry-run] [--prior X Y]     one diagnostic or apply attempt, JSON on stdout
  --request REQ --result RES           long-lived service used by tourtest2.py

The matcher searches only a small window around a trusted prior (the previous
tour point, or the current AMCL pose for a mid-leg stall). A pose is only sent
to AMCL (/initialpose) when the fit is decisively better, lies inside the
window, and the correction is bounded. The seed covariance is kept far inside
the bridge health limits (0.25 m^2 / 0.12 rad^2) so a reseed cannot trip the
latched localization interlock.
"""
import argparse
from collections import deque
import json
import math
import os
from pathlib import Path
import time

import numpy as np
import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.qos import (DurabilityPolicy, QoSProfile, ReliabilityPolicy,
                       qos_profile_sensor_data)
from rclpy.time import Time
from sensor_msgs.msg import LaserScan
from std_srvs.srv import Empty
import tf2_ros

HEALTH_COV = (.25, .25, .12)


def yaw_of(q):
    return math.atan2(2*(q.w*q.z+q.x*q.y), 1-2*(q.y*q.y+q.z*q.z))


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


class Relocalizer:
    def __init__(self, node):
        self.node = node
        self.map = None
        self.scan = None
        self.scan_at = 0.
        self.amcl = None
        self.amcl_at = 0.
        self.odom = deque()
        self.field = None
        self.tf_buffer = tf2_ros.Buffer()
        tf2_ros.TransformListener(self.tf_buffer, node)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.subs = [
            node.create_subscription(OccupancyGrid, '/map', self.receive_map, latched),
            node.create_subscription(LaserScan, '/scan', self.receive_scan,
                                     qos_profile_sensor_data),
            node.create_subscription(Odometry, '/odom', self.receive_odom,
                                     qos_profile_sensor_data),
            node.create_subscription(PoseWithCovarianceStamped, '/amcl_pose',
                                     self.receive_amcl, 10)]
        self.pub = node.create_publisher(PoseWithCovarianceStamped, '/initialpose', 10)
        self.nomotion = node.create_client(Empty, '/request_nomotion_update')

    def receive_map(self, message):
        self.map = message

    def receive_scan(self, message):
        if message.header.frame_id != 'base_link':
            return
        self.scan = message
        self.scan_at = time.monotonic()

    def receive_odom(self, message):
        if message.header.frame_id != 'odom' or message.child_frame_id != 'base_link':
            return
        p, q = message.pose.pose.position, message.pose.pose.orientation
        now = time.monotonic()
        self.odom.append((now, p.x, p.y, yaw_of(q)))
        while self.odom and self.odom[0][0] < now-3.2:
            self.odom.popleft()

    def receive_amcl(self, message):
        if message.header.frame_id != 'map':
            return
        self.amcl = message
        self.amcl_at = time.monotonic()

    def spin_for(self, seconds):
        end = time.monotonic()+seconds
        while rclpy.ok() and time.monotonic() < end:
            rclpy.spin_once(self.node, timeout_sec=.02)

    def wait_until(self, predicate, seconds):
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            rclpy.spin_once(self.node, timeout_sec=.02)
            if predicate():
                return True
        return predicate()

    def scan_inputs(self):
        if self.map is None or self.scan is None or time.monotonic()-self.scan_at > .5:
            return None
        stamps = []
        for message in (self.scan,):
            stamps.append(message.header.stamp.sec+message.header.stamp.nanosec*1e-9)
        if stamps[0] <= 0:
            return None
        grid, scan = self.map, self.scan
        points, ranges = [], []
        for index, value in enumerate(scan.ranges):
            if not math.isfinite(value):
                continue
            if value < max(.5, scan.range_min) or value > min(8., scan.range_max):
                continue
            angle = scan.angle_min+index*scan.angle_increment
            points.append((value*math.cos(angle), value*math.sin(angle)))
            ranges.append(value)
        if len(points) < 120:
            return None
        return grid, scan, np.array(points), np.array(ranges)

    def map_field(self, grid):
        if self.field is not None and self.field['grid'] is grid:
            return self.field
        info = grid.info
        width, height = info.width, info.height
        raw = np.frombuffer(bytes(grid.data), dtype=np.int8).reshape(height, width)
        ring = np.full((height, width), 99, dtype=np.int8)
        occupied = raw >= 50
        ring[occupied] = 0
        current = occupied.copy()
        for step in range(1, 13):
            grown = current.copy()
            grown[1:, :] |= current[:-1, :]
            grown[:-1, :] |= current[1:, :]
            grown[:, 1:] |= current[:, :-1]
            grown[:, :-1] |= current[:, 1:]
            grown[1:, 1:] |= current[:-1, :-1]
            grown[1:, :-1] |= current[:-1, 1:]
            grown[:-1, 1:] |= current[1:, :-1]
            grown[:-1, :-1] |= current[1:, 1:]
            current = grown
            ring[current & (ring == 99)] = step
        ring[raw < 0] = 99
        oa = yaw_of(info.origin.orientation)
        self.field = dict(grid=grid, ring=ring, res=info.resolution,
                          ox=info.origin.position.x, oy=info.origin.position.y,
                          cos=math.cos(oa), sin=math.sin(oa))
        return self.field

    def cells(self, field, xs, ys):
        dx, dy = xs-field['ox'], ys-field['oy']
        mx = field['cos']*dx+field['sin']*dy
        my = -field['sin']*dx+field['cos']*dy
        ix = np.floor(mx/field['res']).astype(np.int64)
        iy = np.floor(my/field['res']).astype(np.int64)
        ring = field['ring']
        inside = (ix >= 0) & (ix < ring.shape[1]) & (iy >= 0) & (iy < ring.shape[0])
        dd = np.full(len(xs), 99, dtype=np.int8)
        dd[inside] = ring[iy[inside], ix[inside]]
        return dd

    def score(self, field, points, pose):
        x, y, theta = pose
        cc, ss = math.cos(theta), math.sin(theta)
        xs = cc*points[:, 0]-ss*points[:, 1]+x
        ys = ss*points[:, 0]+cc*points[:, 1]+y
        dd = self.cells(field, xs, ys)
        return (float(np.minimum(dd, 9).mean()), float(np.mean(dd <= 3)),
                float(np.mean(dd >= 99)))

    def search(self, field, points, center, max_shift, max_yaw):
        cx, cy, cyaw = center
        offsets = np.arange(-max_shift, max_shift+1e-9, .1)
        yaws = np.arange(-max_yaw, max_yaw+1e-9, math.radians(2.))
        edges = (0, len(offsets)-1, len(yaws)-1)
        best = (math.inf, cx, cy, cyaw)
        best_edge = True
        for yi, dyaw in enumerate(yaws):
            cc, ss = math.cos(cyaw+dyaw), math.sin(cyaw+dyaw)
            bx = cc*points[:, 0]-ss*points[:, 1]
            by = ss*points[:, 0]+cc*points[:, 1]
            for xi, dx in enumerate(offsets):
                xs = bx+(cx+dx)
                for yi2, dy in enumerate(offsets):
                    ys = by+(cy+dy)
                    value = float(np.minimum(self.cells(field, xs, ys), 9).mean())
                    if value < best[0]:
                        best = (value, cx+dx, cy+dy, cyaw+dyaw)
                        best_edge = xi in edges[:2] or yi2 in edges[:2] or yi in (0, edges[2])
        fine = []
        for dyaw in np.arange(-math.radians(2.), math.radians(2.)+1e-9, math.radians(.5)):
            for dx in np.arange(-.1, .1+1e-9, .02):
                for dy in np.arange(-.1, .1+1e-9, .02):
                    pose = (best[1]+dx, best[2]+dy, best[3]+dyaw)
                    fine.append((self.score(field, points, pose)[0],
                                 pose[0], pose[1], pose[2]))
        fine.sort()
        value, x, y, theta = fine[0]
        score, inliers, unmatched = self.score(field, points, (x, y, theta))
        return dict(score=score, inliers=inliers, unmatched=unmatched,
                    x=x, y=y, yaw=theta, boundary=best_edge)

    def pose_now(self):
        try:
            transform = self.tf_buffer.lookup_transform('map', 'base_link', Time())
        except Exception:
            return None
        p, q = transform.transform.translation, transform.transform.rotation
        return (p.x, p.y, yaw_of(q))

    def pose_at_scan(self):
        try:
            stamp = Time.from_msg(self.scan.header.stamp)
            transform = self.tf_buffer.lookup_transform('map', 'base_link', stamp)
        except Exception:
            return self.pose_now()
        p, q = transform.transform.translation, transform.transform.rotation
        return (p.x, p.y, yaw_of(q))

    def cov_ok(self, message):
        if message is None:
            return False
        cov = message.pose.covariance
        return all(math.isfinite(v) for v in (cov[0], cov[7], cov[35])) and \
            all(v <= limit for v, limit in zip((cov[0], cov[7], cov[35]), HEALTH_COV))

    def publish(self, pose):
        if not self.wait_until(lambda: self.pub.get_subscription_count() >= 1, 3.):
            return False
        message = PoseWithCovarianceStamped()
        message.header.frame_id = 'map'
        message.header.stamp = self.node.get_clock().now().to_msg()
        message.pose.pose.position.x, message.pose.pose.position.y = pose[0], pose[1]
        message.pose.pose.orientation.z = math.sin(pose[2]/2)
        message.pose.pose.orientation.w = math.cos(pose[2]/2)
        # Tight seed: AMCL's published covariance must stay under the bridge
        # health limits (0.25 m^2 / 0.12 rad^2) for the whole tour.
        message.pose.covariance[0] = message.pose.covariance[7] = .04
        message.pose.covariance[35] = .02
        self.pub.publish(message)
        return True

    def force_update(self):
        # AMCL may not republish and reprocess a stationary scan after a
        # reseed; the same service the stack's maintainer uses forces it.
        if not self.wait_until(self.nomotion.service_is_ready, 2.):
            return
        for _ in range(2):
            future = self.nomotion.call_async(Empty.Request())
            self.wait_until(future.done, 1.)
            self.spin_for(.2)

    def verify(self, target, points, field, best_score, seconds=5.):
        published = time.monotonic()
        last_cov = None
        verification = {}
        self.force_update()
        while time.monotonic()-published < seconds:
            rclpy.spin_once(self.node, timeout_sec=.05)
            if self.amcl_at <= published:
                continue
            last_cov = self.amcl.pose.covariance
            if not self.cov_ok(self.amcl):
                continue
            pose = self.pose_now()
            if pose is None:
                continue
            distance = math.hypot(pose[0]-target[0], pose[1]-target[1])
            angle = abs(wrap(pose[2]-target[2]))
            if distance <= .35 and angle <= math.radians(10.):
                score, inliers, _ = self.score(field, points, pose)
                verification = dict(verified=score <= best_score*1.15,
                                    pose=list(pose), score=score, inliers=inliers,
                                    covariance=list(last_cov))
                if verification['verified']:
                    return verification
        return dict(verification, verified=False,
                    covariance=(list(last_cov) if last_cov is not None else None))

    def attempt(self, mode, prior, max_shift, max_yaw, timeout,
                min_gain, min_inliers, max_correction, max_yaw_correction):
        started = time.monotonic()
        result = dict(applied=False, verified=False, reason='', mode=mode,
                      prior=list(prior) if prior else None)
        inputs = None
        if not self.wait_until(lambda: self.scan_inputs() is not None, min(timeout, 8.)):
            result['reason'] = 'inputs_missing'
            return result
        inputs = self.scan_inputs()
        if inputs is None:
            result['reason'] = 'inputs_missing'
            return result

        def stationary():
            if not self.odom or time.monotonic()-self.odom[-1][0] > .5:
                return False
            if self.odom[-1][0]-self.odom[0][0] < 1.2:
                return False
            _, x, y, a = self.odom[-1]
            return all(math.hypot(px-x, py-y) < .02 and abs(wrap(pa-a)) < .03
                       for _, px, py, pa in self.odom)

        if not self.wait_until(stationary, max(.5, min(timeout, 3.))):
            result['reason'] = 'moving'
            return result

        inputs = self.scan_inputs()
        if inputs is None:
            result['reason'] = 'inputs_missing'
            return result
        grid, scan, points, ranges = inputs
        pose = self.pose_at_scan()
        if pose is None:
            result['reason'] = 'tf_missing'
            return result
        field = self.map_field(grid)
        before, before_inliers, _ = self.score(field, points, pose)
        center = (prior[0], prior[1], pose[2]) if prior else pose
        match = self.search(field, points[::2], center, max_shift, max_yaw)
        score, inliers, unmatched = self.score(
            field, points, (match['x'], match['y'], match['yaw']))
        match.update(score=score, inliers=inliers, unmatched=unmatched)
        delta = (match['x']-pose[0], match['y']-pose[1], wrap(match['yaw']-pose[2]))
        gain = (before-match['score'])/before if before > 0 else 0.
        result.update(from_=list(pose), to=[match['x'], match['y'], match['yaw']],
                      delta=list(delta), score_before=before, score_after=match['score'],
                      inliers=match['inliers'], inliers_before=before_inliers,
                      gain=gain, boundary=match['boundary'],
                      points=int(len(points)), ranges=[float(ranges.min()), float(ranges.max())],
                      match_ms=int((time.monotonic()-started)*1000),
                      amcl_cov=(list(self.amcl.pose.covariance)
                                if self.amcl is not None else None))
        correction = math.hypot(delta[0], delta[1])
        if mode == 'report':
            result['reason'] = 'report'
            return result
        if match['boundary']:
            result['reason'] = 'ambiguous_boundary'
            return result
        if gain < min_gain:
            result['reason'] = 'insufficient_gain'
            return result
        if match['inliers'] < min_inliers:
            result['reason'] = 'insufficient_inliers'
            return result
        if correction > max_correction or abs(delta[2]) > max_yaw_correction:
            result['reason'] = 'correction_out_of_bounds'
            return result
        if correction < .05 and abs(delta[2]) < math.radians(.5):
            result['reason'] = 'no_correction_needed'
            return result
        if not self.publish((match['x'], match['y'], match['yaw'])):
            result['reason'] = 'initialpose_unavailable'
            return result
        result['applied'] = True
        verification = self.verify((match['x'], match['y'], match['yaw']),
                                   points, field, match['score'])
        result.update(verification)
        result['amcl_cov'] = verification.get('covariance')
        result['reason'] = 'applied' if verification['verified'] else 'unverified'
        return result


def write_json(path, data):
    temporary = str(path)+'.tmp'
    Path(temporary).write_text(json.dumps(data, allow_nan=False))
    os.replace(temporary, path)


def serve(relocalizer, request_path, result_path, duration, settings):
    started = time.monotonic()
    parent = os.getppid()
    last_seq = 0
    while rclpy.ok():
        rclpy.spin_once(relocalizer.node, timeout_sec=.05)
        now = time.monotonic()
        if duration and now-started > duration:
            break
        if os.getppid() != parent:
            break
        try:
            request = json.loads(Path(request_path).read_text())
            seq = int(request['seq'])
        except (OSError, ValueError, TypeError, KeyError):
            continue
        if seq <= last_seq:
            continue
        last_seq = seq
        mode = request.get('mode', 'report')
        prior = request.get('prior')
        try:
            result = relocalizer.attempt(
                mode, prior,
                float(request.get('max_shift', settings.max_shift)),
                float(request.get('max_yaw', settings.max_yaw)),
                float(request.get('timeout', settings.timeout)),
                settings.min_gain, settings.min_inliers,
                settings.max_correction, settings.max_yaw_correction)
        except Exception as exc:
            result = dict(applied=False, verified=False, reason='error: '+str(exc))
        result['seq'] = seq
        write_json(result_path, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--prior', nargs=2, type=float, metavar=('X', 'Y'))
    parser.add_argument('--request')
    parser.add_argument('--result')
    parser.add_argument('--duration', type=float, default=0.)
    parser.add_argument('--timeout', type=float, default=12.)
    parser.add_argument('--max-shift', type=float, default=.6)
    parser.add_argument('--max-yaw', type=float, default=math.radians(12.))
    parser.add_argument('--min-gain', type=float, default=.20)
    parser.add_argument('--min-inliers', type=float, default=.55)
    parser.add_argument('--max-correction', type=float, default=.9)
    parser.add_argument('--max-yaw-correction', type=float, default=.30)
    args = parser.parse_args()
    if not args.once and not (args.request and args.result):
        parser.error('use --once or --request/--result')
    rclpy.init()
    node = rclpy.create_node('guidebot_station_relocalization')
    relocalizer = Relocalizer(node)
    try:
        if args.once:
            result = relocalizer.attempt(
                'report' if args.dry_run else 'apply',
                tuple(args.prior) if args.prior else None,
                args.max_shift, args.max_yaw, args.timeout,
                args.min_gain, args.min_inliers,
                args.max_correction, args.max_yaw_correction)
            print(json.dumps(result, allow_nan=False), flush=True)
        else:
            serve(relocalizer, args.request, args.result, args.duration, args)
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Estimate the map-frame bearing of the nearest crowd from the 2D scan.

New file (2026-12-01). Full copy of crowd_heading.py; the only behaviour
change is that a snapshot which fails the confidence gate still reports
`best_heading` (the winning bearing of the cross-frame vote), so the arrival
turn in tourtest12.py can start toward that guess immediately instead of
waiting a second scan window. `ok` and the confidence/support fields keep
their old meaning; callers that ignore best_heading behave as before.

Read-only: subscribes /map, /scan and TF, publishes nothing, never commands
motion.

A scan return is "residual" when it is free map space, sits >--residual-m from
the static map, and lies at least --standoff m in front of the mapped surface
along the same bearing. The standoff gate is what keeps AMCL drift from
turning walls into people: a wall seen 0.3 m off still fails it, a person
standing 1+ m in front of a wall passes.

Residual returns are clustered by sensor angle; the largest compact cluster
wins, and neighbours within --group-deg are merged into a weighted group
heading. A short window of frames is voted so a passing pedestrian cannot
steer the turn on its own; low confidence returns ok=false and the caller
falls back to its per-station heading.

Modes:
  --once                          collect one window, print JSON, exit
  --request REQ --result RES      service used by tourtest12.py (seq/file protocol)
"""
import argparse
import json
import math
import os
from pathlib import Path
import time

import numpy as np
import rclpy
from nav_msgs.msg import OccupancyGrid
from rclpy.qos import (DurabilityPolicy, QoSProfile, ReliabilityPolicy,
                       qos_profile_sensor_data)
from rclpy.time import Time
from sensor_msgs.msg import LaserScan
import tf2_ros


def yaw_of(q):
    return math.atan2(2*(q.w*q.z+q.x*q.y), 1-2*(q.y*q.y+q.z*q.z))


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def circular_mean(angles, weights=None):
    angles = np.asarray(angles, dtype=float)
    weights = np.ones(len(angles)) if weights is None else np.asarray(weights, dtype=float)
    return math.atan2(float(np.sum(weights*np.sin(angles))),
                      float(np.sum(weights*np.cos(angles))))


class CrowdLocator:
    def __init__(self, node):
        self.node = node
        self.map = None
        self.scan = None
        self.scan_at = 0.
        self.scan_count = 0
        self.field = None
        self.tf_buffer = tf2_ros.Buffer()
        tf2_ros.TransformListener(self.tf_buffer, node)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        node.create_subscription(OccupancyGrid, '/map', self.receive_map, latched)
        node.create_subscription(LaserScan, '/scan', self.receive_scan,
                                 qos_profile_sensor_data)

    def receive_map(self, message):
        self.map = message

    def receive_scan(self, message):
        if message.header.frame_id != 'base_link':
            return
        self.scan = message
        self.scan_at = time.monotonic()
        self.scan_count += 1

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

    def map_field(self, grid):
        if self.field is not None and self.field['grid'] is grid:
            return self.field
        info = grid.info
        width, height = info.width, info.height
        raw = np.frombuffer(bytes(grid.data), dtype=np.int8).reshape(height, width).copy()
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
        self.field = dict(grid=grid, raw=raw, ring=ring, res=info.resolution,
                          ox=info.origin.position.x, oy=info.origin.position.y,
                          cos=math.cos(oa), sin=math.sin(oa))
        return self.field

    def grid_index(self, field, xs, ys):
        dx, dy = xs-field['ox'], ys-field['oy']
        mx = field['cos']*dx+field['sin']*dy
        my = -field['sin']*dx+field['cos']*dy
        ix = np.floor(mx/field['res']).astype(np.int64)
        iy = np.floor(my/field['res']).astype(np.int64)
        height, width = field['ring'].shape
        inside = (ix >= 0) & (ix < width) & (iy >= 0) & (iy < height)
        return ix, iy, inside

    def ray_distance(self, field, pose, bearing, max_range):
        """Distance along a map-frame bearing to the first occupied cell."""
        raw, res = field['raw'], field['res']
        step = max(.02, res*.5)
        c, s = math.cos(bearing), math.sin(bearing)
        distance = max(.1, res)
        while distance <= max_range:
            x, y = pose[0]+c*distance, pose[1]+s*distance
            dx, dy = x-field['ox'], y-field['oy']
            ix = int(math.floor((field['cos']*dx+field['sin']*dy)/res))
            iy = int(math.floor((-field['sin']*dx+field['cos']*dy)/res))
            if ix < 0 or iy < 0 or iy >= raw.shape[0] or ix >= raw.shape[1]:
                return max_range
            if raw[iy, ix] >= 50:
                return distance
            distance += step
        return max_range

    def frame(self, settings):
        if self.map is None or self.scan is None or time.monotonic()-self.scan_at > .5:
            return None
        pose = self.pose_at_scan()
        if pose is None:
            return None
        field = self.map_field(self.map)
        scan = self.scan
        ranges = np.asarray(scan.ranges, dtype=np.float64)
        angles = scan.angle_min + np.arange(len(ranges))*scan.angle_increment
        good = (np.isfinite(ranges)
                & (ranges >= max(settings.range_min, scan.range_min))
                & (ranges <= min(settings.range_max, scan.range_max)))
        cc, ss = math.cos(pose[2]), math.sin(pose[2])
        # Zero out inf/nan returns before the grid math; `good` masks them out.
        safe = np.where(good, ranges, 0.)
        xs = cc*safe*np.cos(angles) - ss*safe*np.sin(angles) + pose[0]
        ys = ss*safe*np.cos(angles) + cc*safe*np.sin(angles) + pose[1]
        ix, iy, inside = self.grid_index(field, xs, ys)
        raw = np.full(len(xs), -1, dtype=np.int8)
        raw[inside] = field['raw'][iy[inside], ix[inside]]
        ring = np.full(len(xs), 99, dtype=np.int8)
        ring[inside] = field['ring'][iy[inside], ix[inside]]
        free = inside & (raw >= 0) & (raw < 50)
        residual = (good & free
                    & ((ring == 99) | (ring.astype(np.float64)*field['res'] > settings.residual_m)))
        keep = np.flatnonzero(residual)
        frame = dict(pose=list(pose), clusters=0, ok=False, reason='no_residual',
                     points=int(keep.size), stamp=time.time())
        if keep.size == 0:
            return frame
        bearings = np.arctan2(ys[keep]-pose[1], xs[keep]-pose[0])
        sensor = angles[keep]
        radii = ranges[keep]
        order = np.argsort(sensor)
        px, py = xs[keep], ys[keep]
        # A person in front of a wall is angularly contiguous with it; split
        # on a range jump as well or the wall's huge span rejects the cluster.
        jump = np.hypot(np.diff(px[order]), np.diff(py[order])) > settings.jump_m
        breaks = np.flatnonzero((np.diff(sensor[order]) > settings.gap) | jump) + 1
        clusters = []
        for group in np.split(order, breaks):
            if group.size < settings.min_points:
                continue
            group_bearings = bearings[group]
            heading = circular_mean(group_bearings)
            deviations = np.arctan2(np.sin(group_bearings-heading),
                                    np.cos(group_bearings-heading))
            span = math.degrees(float(deviations.max()-deviations.min()))
            if span > settings.max_span_deg:
                continue
            mean_range = float(np.mean(radii[group]))
            wall = self.ray_distance(field, pose, heading, settings.range_max)
            if wall < settings.range_max and mean_range > wall-settings.standoff:
                continue
            clusters.append(dict(heading=heading, points=int(group.size),
                                 span=span, range=mean_range))
        frame['clusters'] = len(clusters)
        if not clusters:
            frame['reason'] = 'no_cluster'
            return frame
        # Keep every compact cluster for cross-frame voting; a moving group can
        # change which one is largest from frame to frame.
        frame['all'] = [dict(heading=c['heading'], points=c['points'],
                             span=c['span'], range=c['range'])
                        for c in clusters]
        best = max(clusters, key=lambda c: c['points'])
        merged = [c for c in clusters
                  if abs(wrap(c['heading']-best['heading'])) <= settings.group_deg]
        weights = [c['points'] for c in merged]
        frame.update(ok=True, reason='ok', heading=circular_mean(
            [c['heading'] for c in merged], weights),
            points=int(np.median([c['points'] for c in merged])),
            span_deg=round(float(np.median([c['span'] for c in merged])), 1),
            range_m=round(float(np.median([c['range'] for c in merged])), 2))
        return frame

    def spin_for(self, seconds):
        end = time.monotonic()+seconds
        while rclpy.ok() and time.monotonic() < end:
            rclpy.spin_once(self.node, timeout_sec=.02)

    def snapshot(self, settings, seconds):
        started = time.monotonic()
        frames = []
        pose = None
        processed = -1
        while rclpy.ok() and time.monotonic()-started < seconds:
            rclpy.spin_once(self.node, timeout_sec=.05)
            if self.scan_count == processed:
                continue
            processed = self.scan_count
            frame = self.frame(settings)
            if frame is None:
                continue
            pose = frame['pose']
            if frame['ok']:
                frames.append(frame)
        result = dict(ok=False, reason='', pose=pose, frames=len(frames),
                      stamp=time.time())
        if not frames:
            result['reason'] = 'too_few_frames'
            return result
        headings = np.array([f['heading'] for f in frames])
        weights = np.array([f['points'] for f in frames], dtype=float)
        best_heading, best_support = None, -1.
        for frame in frames:
            delta = np.abs(np.arctan2(np.sin(headings-frame['heading']),
                                      np.cos(headings-frame['heading'])))
            support = float(weights[delta <= settings.vote_deg].sum())
            if support > best_support:
                best_support, best_heading = support, frame['heading']
        confidence = best_support/float(weights.sum())
        support = [f for f in frames if abs(wrap(f['heading']-best_heading)) <= settings.vote_deg]
        # The winning bearing is reported even when the vote fails the gate:
        # it is the best available guess and lets the arrival turn start now.
        result.update(confidence=round(confidence, 2), support=len(support),
                      best_heading=best_heading,
                      best_points=(int(np.median([f['points'] for f in support]))
                                   if support else None),
                      best_range_m=(round(float(np.median([f['range_m'] for f in support])), 2)
                                    if support else None))
        if len(frames) < settings.min_frames:
            result['reason'] = 'too_few_frames'
            return result
        if confidence < settings.confidence or len(support) < settings.min_frames:
            result['reason'] = 'low_confidence'
            return result
        result.update(
            ok=True, reason='ok',
            heading=circular_mean([f['heading'] for f in support],
                                  [f['points'] for f in support]),
            points=int(np.median([f['points'] for f in support])),
            span_deg=round(float(np.median([f['span_deg'] for f in support])), 1),
            range_m=round(float(np.median([f['range_m'] for f in support])), 2),
            people=int(np.median([f['clusters'] for f in support])),
            support=len(support))
        return result


def write_json(path, data):
    temporary = str(path)+'.tmp'
    Path(temporary).write_text(json.dumps(data, allow_nan=False))
    os.replace(temporary, path)


def serve(locator, request_path, result_path, duration, settings):
    started = time.monotonic()
    parent = os.getppid()
    last_seq = 0
    while rclpy.ok():
        rclpy.spin_once(locator.node, timeout_sec=.05)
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
        try:
            result = locator.snapshot(settings, float(request.get('timeout', settings.window)))
        except Exception as exc:
            result = dict(ok=False, reason='error: '+str(exc))
        result['seq'] = seq
        write_json(result_path, result)


class Settings:
    pass


def make_settings(args):
    settings = Settings()
    settings.window = args.window
    settings.min_frames = args.min_frames
    settings.vote_deg = math.radians(args.vote_deg)
    settings.confidence = args.confidence
    settings.range_min = args.range_min
    settings.range_max = args.range_max
    settings.residual_m = args.residual_m
    settings.gap = math.radians(args.gap_deg)
    settings.jump_m = args.jump_m
    settings.min_points = args.min_points
    settings.max_span_deg = args.max_span_deg
    settings.group_deg = math.radians(args.group_deg)
    settings.standoff = args.standoff
    return settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--request')
    parser.add_argument('--result')
    parser.add_argument('--duration', type=float, default=0.)
    parser.add_argument('--window', type=float, default=2.5)
    parser.add_argument('--min-frames', type=int, default=4)
    parser.add_argument('--vote-deg', type=float, default=12.)
    parser.add_argument('--confidence', type=float, default=.6)
    parser.add_argument('--range-min', type=float, default=.6)
    parser.add_argument('--range-max', type=float, default=5.0)
    parser.add_argument('--residual-m', type=float, default=.20)
    parser.add_argument('--gap-deg', type=float, default=10.)
    parser.add_argument('--jump-m', type=float, default=.3)
    parser.add_argument('--min-points', type=int, default=5)
    parser.add_argument('--max-span-deg', type=float, default=90.)
    parser.add_argument('--group-deg', type=float, default=35.)
    parser.add_argument('--standoff', type=float, default=.4)
    args = parser.parse_args()
    if not args.once and not (args.request and args.result):
        parser.error('use --once or --request/--result')
    settings = make_settings(args)
    rclpy.init()
    node = rclpy.create_node('guidebot_crowd_heading2')
    locator = CrowdLocator(node)
    try:
        if args.once:
            print(json.dumps(locator.snapshot(settings, args.window),
                             allow_nan=False), flush=True)
        else:
            serve(locator, args.request, args.result, args.duration, settings)
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()

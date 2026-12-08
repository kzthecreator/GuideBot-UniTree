#!/usr/bin/env python3
"""Candidate 03: retain residual voting and gate it on scan/map agreement."""
import argparse
import json
import math
import time
import numpy as np
import crowd_heading2 as legacy
from crowd_geometry02 import GeometrySettings, candidate_geometry, wall_mask


class CrowdLocator070401(legacy.CrowdLocator):
    def __init__(self, node, geometry=None):
        super().__init__(node)
        self.geometry = geometry or GeometrySettings(
            cluster_line_min_length=.35, cluster_line_max_error=.025)
        self.observations = []

    def pose_at_scan(self):
        try:
            stamp = legacy.Time.from_msg(self.scan.header.stamp)
            transform = self.tf_buffer.lookup_transform('map', 'base_link', stamp)
        except Exception:
            return None
        position = transform.transform.translation
        return position.x, position.y, legacy.yaw_of(transform.transform.rotation)

    def frame(self, settings):
        if self.map is None or self.scan is None or time.monotonic()-self.scan_at > .5:
            return None
        pose = self.pose_at_scan()
        if pose is None:
            return None
        field = self.map_field(self.map)
        scan = self.scan
        ranges = np.asarray(scan.ranges, dtype=np.float64)
        angles = scan.angle_min+np.arange(len(ranges))*scan.angle_increment
        alignment_good = (np.isfinite(ranges)
                          & (ranges >= max(.5, scan.range_min))
                          & (ranges <= min(8., scan.range_max)))
        good = (np.isfinite(ranges)
                & (ranges >= max(settings.range_min, scan.range_min))
                & (ranges <= min(settings.range_max, scan.range_max)))
        safe = np.where(alignment_good, ranges, 0.)
        local = np.column_stack((safe*np.cos(angles), safe*np.sin(angles)))
        walls = np.zeros(len(ranges), dtype=bool)
        walls[good] = wall_mask(local[good], self.geometry)
        cc, ss = math.cos(pose[2]), math.sin(pose[2])
        xs = cc*local[:, 0]-ss*local[:, 1]+pose[0]
        ys = ss*local[:, 0]+cc*local[:, 1]+pose[1]
        indices_x, indices_y, inside = self.grid_index(field, xs, ys)
        raw = np.full(len(xs), -1, dtype=np.int8)
        raw[inside] = field['raw'][indices_y[inside], indices_x[inside]]
        ring = np.full(len(xs), 99, dtype=np.int8)
        ring[inside] = field['ring'][indices_y[inside], indices_x[inside]]
        free = inside & (raw >= 0) & (raw < 50)
        residual = (good & free
                    & ((ring == 99) | (ring.astype(float)*field['res'] > settings.residual_m)))
        keep = np.flatnonzero(residual & ~walls)
        diagnostics = dict(wall_points=int(walls.sum()),
                           residual_points=int(residual.sum()),
                           remaining_points=int(keep.size), rejected={}, candidates=[])
        self.observations.append(diagnostics)
        frame = dict(pose=list(pose), clusters=0, ok=False, reason='no_residual',
                     points=int(keep.size), stamp=time.time())
        agreement = ring[alignment_good].astype(float)
        aligned = (agreement.size >= 120 and np.minimum(agreement, 9).mean() <= 1.5
                   and np.mean(agreement <= 3) >= .85 and np.mean(agreement == 99) <= .05)
        diagnostics['alignment_ok'] = bool(aligned)
        diagnostics['alignment'] = dict(points=int(agreement.size),
            score=float(np.minimum(agreement, 9).mean()) if agreement.size else None,
            inliers=float(np.mean(agreement <= 3)) if agreement.size else None,
            unknown=float(np.mean(agreement == 99)) if agreement.size else None)
        if not aligned:
            frame['reason'] = 'scan_map_mismatch'
            return frame
        if not keep.size:
            return frame
        bearings = np.arctan2(ys[keep]-pose[1], xs[keep]-pose[0])
        sensor, radii = angles[keep], ranges[keep]
        order = np.argsort(sensor)
        candidate_points = local[keep]
        jump = np.linalg.norm(np.diff(candidate_points[order], axis=0), axis=1) > settings.jump_m
        breaks = np.flatnonzero((np.diff(sensor[order]) > settings.gap) | jump)+1
        clusters = []

        def reject(reason):
            diagnostics['rejected'][reason] = diagnostics['rejected'].get(reason, 0)+1

        for group in np.split(order, breaks):
            if group.size < settings.min_points:
                reject('too_few_points')
                continue
            geometry = candidate_geometry(candidate_points[group], self.geometry)
            if not geometry['ok']:
                reject(geometry['reason'])
                continue
            group_bearings = bearings[group]
            heading = legacy.circular_mean(group_bearings)
            deviations = np.arctan2(np.sin(group_bearings-heading),
                                    np.cos(group_bearings-heading))
            span = math.degrees(float(deviations.max()-deviations.min()))
            if span > settings.max_span_deg:
                reject('angular_span')
                continue
            mean_range = float(np.mean(radii[group]))
            wall = self.ray_distance(field, pose, heading, settings.range_max)
            if wall < settings.range_max and mean_range > wall-settings.standoff:
                reject('map_wall_standoff')
                continue
            cluster = dict(heading=heading, points=int(group.size),
                           span=span, range=mean_range)
            clusters.append(cluster)
            diagnostics['candidates'].append(dict(cluster, geometry=geometry))
        frame['clusters'] = len(clusters)
        if not clusters:
            frame['reason'] = 'no_geometry_candidate'
            return frame
        frame['all'] = [dict(cluster) for cluster in clusters]
        best = max(clusters, key=lambda cluster: cluster['points'])
        merged = [cluster for cluster in clusters
                  if abs(legacy.wrap(cluster['heading']-best['heading'])) <= settings.group_deg]
        frame.update(ok=True, reason='ok', heading=legacy.circular_mean(
            [cluster['heading'] for cluster in merged], [cluster['points'] for cluster in merged]),
            points=int(np.median([cluster['points'] for cluster in merged])),
            span_deg=round(float(np.median([cluster['span'] for cluster in merged])), 1),
            range_m=round(float(np.median([cluster['range'] for cluster in merged])), 2))
        try:
            stamp = legacy.Time.from_msg(scan.header.stamp)
            transform = self.tf_buffer.lookup_transform('odom', 'base_link', stamp)
            position = transform.transform.translation
            odom_yaw = legacy.yaw_of(transform.transform.rotation)
            local_angle = legacy.wrap(frame['heading']-pose[2])
            frame['target_odom'] = [position.x+frame['range_m']*math.cos(odom_yaw+local_angle),
                                    position.y+frame['range_m']*math.sin(odom_yaw+local_angle)]
            frame['observation_stamp'] = time.time()
            self.target_frames.append(dict(frame))
        except Exception:
            frame.update(ok=False, reason='scan_time_odom_missing')
        return frame

    def snapshot(self, settings, seconds):
        self.observations = []
        self.target_frames = []
        result = super().snapshot(settings, seconds)
        rejected = {}
        for observation in self.observations:
            for reason, count in observation['rejected'].items():
                rejected[reason] = rejected.get(reason, 0)+count
        result.update(detector='03', geometry=dict(
            processed_frames=len(self.observations),
            wall_points_max=max((item['wall_points'] for item in self.observations), default=0),
            rejected=rejected,
            last_frame=self.observations[-1] if self.observations else None))
        processed = len(self.observations)
        coverage = float(result.get('support') or 0)/processed if processed else 0.
        result['temporal_coverage'] = coverage
        if result.get('ok') and coverage < .5:
            result.update(ok=False, heading=None, reason='insufficient_temporal_support')
        result['detector'] = '070401'
        if result.get('ok'):
            supported = [frame for frame in self.target_frames
                if abs(legacy.wrap(frame['heading']-result['heading'])) <= settings.vote_deg]
            if len(supported) < settings.min_frames:
                return dict(result, ok=False, reason='odom_target_insufficient_support')
            targets = np.asarray([frame['target_odom'] for frame in supported])
            target = np.median(targets, axis=0)
            spread = np.linalg.norm(targets-target, axis=1)
            result['target_spread_m'] = float(np.quantile(spread, .8))
            if result['target_spread_m'] > .5:
                return dict(result, ok=False, reason='odom_target_unstable')
            result['target_odom'] = target.tolist()
            result['observation_stamp'] = supported[-1]['observation_stamp']
        return result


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
    parser.add_argument('--range-max', type=float, default=5.)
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
    settings = legacy.make_settings(args)
    legacy.rclpy.init()
    node = legacy.rclpy.create_node('guidebot_crowd_heading070401')
    locator = CrowdLocator070401(node)
    try:
        if args.once:
            print(json.dumps(locator.snapshot(settings, args.window), allow_nan=False), flush=True)
        else:
            legacy.serve(locator, args.request, args.result, args.duration, settings)
    finally:
        node.destroy_node()
        if legacy.rclpy.ok():
            legacy.rclpy.shutdown()


if __name__ == '__main__':
    main()

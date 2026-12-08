"""Stationary, route-constrained recovery; legacy small-window requests remain supported."""
import argparse
import json
import math
import os
from pathlib import Path
import time

import station_relocalization as legacy
from arrival_latency_01 import stationary_window
from global_recovery04 import GlobalSearch
from drift_recovery0704 import RecoveryField as MatchField
from drift_recovery0704 import RecoverySearch, compose, inverse, recovery_quality_ok


class RecoveryRelocalizer(legacy.Relocalizer):
    def check_active(self):
        if os.getppid() != self.session_parent:
            raise RuntimeError('relocalization_cancelled')
        try:
            current=json.loads(Path(self.request_path).read_text())
        except (OSError,ValueError):
            raise RuntimeError('relocalization_cancelled')
        if current.get('seq') != self.request_seq:
            raise RuntimeError('relocalization_superseded')
        if current.get('require_enable',True) and not Path(self.enable_path).is_file():
            raise RuntimeError('relocalization_disarmed')
        try:
            lease=json.loads(Path(current['lease_path']).read_text())
            if lease.get('run')!=current.get('run') or lease.get('expires',0)<=time.time():
                raise RuntimeError('relocalization_lease_expired')
            try:
                command=json.loads(Path(current['command_path']).read_text())
            except (OSError,ValueError):
                command={}
            if command.get('run')==current.get('run') and command.get('command')=='stop':
                raise RuntimeError('relocalization_stopped')
        except (KeyError,OSError,ValueError):
            raise RuntimeError('relocalization_lease_unavailable')

    def wait_until(self,predicate,seconds):
        def checked():
            self.check_active()
            return predicate()
        return super().wait_until(checked,seconds)

    def publish(self,pose):
        if not self.wait_until(lambda:self.pub.get_subscription_count()>=1,3.):return False
        message=legacy.PoseWithCovarianceStamped()
        message.header.frame_id='map'
        message.header.stamp=self.node.get_clock().now().to_msg()
        message.pose.pose.position.x,message.pose.pose.position.y=pose[:2]
        message.pose.pose.orientation.z=math.sin(pose[2]/2)
        message.pose.pose.orientation.w=math.cos(pose[2]/2)
        message.pose.covariance[0]=message.pose.covariance[7]=.04
        message.pose.covariance[35]=.02
        self.check_active()
        if not self.quiet():return False
        self.pub.publish(message)
        return True

    def pose_at_scan(self):
        captured = self.capture()
        return None if captured is None else captured['pose']

    def quiet(self):
        return stationary_window(self.odom, time.monotonic())

    def capture(self):
        inputs = self.scan_inputs()
        if inputs is None or not self.quiet():
            return None
        grid, scan, points, ranges = inputs
        try:
            stamp = legacy.Time.from_msg(scan.header.stamp)
            map_pose = self.tf_buffer.lookup_transform('map', 'base_link', stamp)
            odom_pose = self.tf_buffer.lookup_transform('odom', 'base_link', stamp)
        except Exception:
            return None

        def planar(transform):
            position = transform.transform.translation
            return position.x, position.y, legacy.yaw_of(transform.transform.rotation)

        return dict(grid=grid, points=points, pose=planar(map_pose), odom=planar(odom_pose),
                    stamp=(scan.header.stamp.sec, scan.header.stamp.nanosec))

    def capture_after(self, previous, seconds=2.):
        result = []

        def fresh():
            captured = self.capture()
            if captured is None or captured['stamp'] == previous:
                return False
            result.append(captured)
            return True

        return result[-1] if self.wait_until(fresh, seconds) else None

    def attempt_wide(self, mode, path, timeout=20., global_search=False):
        started = time.monotonic()
        result = dict(applied=False, verified=False, reason='', profile='global04' if global_search else 'drift06', mode=mode)
        if mode not in ('apply', 'report'):
            return dict(result, reason='invalid_mode')
        if not self.wait_until(self.quiet, min(6., timeout)):
            return dict(result, reason='moving')
        first = self.capture_after(None)
        if first is None:
            return dict(result, reason='fresh_scan_tf_unavailable')
        field = MatchField(first['grid'])
        self.check_active()
        matcher = GlobalSearch(field) if global_search else RecoverySearch(field)
        if global_search:
            search = matcher.search(first['points'],first['pose'],path,
                deadline=started+timeout-15.,checkpoint=self.check_active)
        else:
            search = matcher.search(first['points'], first['pose'], path)
        if not global_search and search.get('reason') == 'recovery_search_boundary':
            search = matcher.search(first['points'], first['pose'], path, yaw_degrees=16.)
            search['expanded_yaw_degrees'] = 16.
        result.update(search, from_=list(first['pose']), match_ms=int((time.monotonic()-started)*1000))
        if not search['ok']:
            return result
        candidate = tuple(search['pose'])
        corrected_odom = compose(candidate, inverse(first['odom']))
        confirmed = []
        last_stamp = first['stamp']
        for _ in range(3):
            current = self.capture_after(last_stamp)
            if current is None or current['grid'] is not first['grid']:
                return dict(result, ok=False, reason='independent_scan_unavailable')
            predicted = compose(corrected_odom, current['odom'])
            quality = field.evaluate(current['points'], predicted)
            confirmed.append(quality)
            if not recovery_quality_ok(quality):
                return dict(result, ok=False, reason='independent_scans_disagree', confirmations=confirmed)
            last_stamp = current['stamp']
        result['confirmations'] = confirmed
        if mode == 'report':
            return dict(result, reason='report_candidate_not_applied')
        current = self.capture_after(last_stamp)
        if current is None or current['grid'] is not first['grid'] or not self.quiet():
            return dict(result, ok=False, reason='stationarity_lost_before_apply')
        candidate = compose(corrected_odom, current['odom'])
        pre_apply = field.evaluate(current['points'], candidate)
        if not recovery_quality_ok(pre_apply):
            return dict(result, ok=False, reason='final_scan_disagrees')
        if time.monotonic()-started > timeout-12.:
            return dict(result, ok=False, reason='recovery_budget_exhausted_before_apply')
        if not self.publish(candidate):
            return dict(result, ok=False, reason='initialpose_unavailable')
        result['applied'] = True
        verification = self.verify(candidate, current['points'], self.map_field(current['grid']),
                                   pre_apply['score'])
        result.update(verification)
        if not verification.get('verified'):
            return dict(result, reason='unverified')
        last_stamp = current['stamp']
        postchecks = []
        for _ in range(3):
            observed = self.capture_after(last_stamp)
            if observed is None or observed['grid'] is not first['grid']:
                return dict(result, verified=False, reason='post_apply_scan_unavailable')
            quality = field.evaluate(observed['points'], observed['pose'])
            postchecks.append(quality)
            if not recovery_quality_ok(quality):
                return dict(result, verified=False, reason='post_apply_geometry_failed', postchecks=postchecks)
            last_stamp = observed['stamp']
        return dict(result, verified=True, reason='applied_and_multiscan_verified', postchecks=postchecks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', required=True)
    parser.add_argument('--result', required=True)
    parser.add_argument('--enable',required=True)
    parser.add_argument('--duration', type=float, default=7200.)
    args = parser.parse_args()
    legacy.rclpy.init()
    node = legacy.rclpy.create_node('guidebot_relocalization04')
    locator = RecoveryRelocalizer(node)
    parent = os.getppid()
    locator.session_parent=parent
    locator.enable_path=args.enable
    locator.request_path=args.request
    started = time.monotonic()
    last_sequence = 0
    try:
        while legacy.rclpy.ok() and os.getppid() == parent:
            legacy.rclpy.spin_once(node, timeout_sec=.03)
            if args.duration and time.monotonic()-started >= args.duration:
                break
            try:
                request = json.loads(Path(args.request).read_text())
                sequence = int(request['seq'])
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if sequence <= last_sequence:
                continue
            last_sequence = sequence
            try:
                mode = request.get('mode', 'report')
                locator.request_seq=sequence
                if request.get('reason') in ('drift06','global04'):
                    result = locator.attempt_wide(mode, request.get('path', []),
                                                 float(request.get('timeout', 20.)),global_search=request.get('reason')=='global04')
                else:
                    result = locator.attempt(mode, request.get('prior'),
                        float(request.get('max_shift', .6)), float(request.get('max_yaw', math.radians(12.))),
                        float(request.get('timeout', 20.)), .20, .55, .9, .30)
            except Exception as exc:
                result = dict(applied=False, verified=False, reason='error: '+str(exc))
            legacy.write_json(args.result, dict(result, seq=sequence))
    finally:
        node.destroy_node()
        if legacy.rclpy.ok():
            legacy.rclpy.shutdown()


if __name__ == '__main__':
    main()

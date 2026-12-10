"""Parallel odometry stop and AMCL stability evidence; no ROS or motion output."""
from collections import deque
import math

from localization_confirmation import PoseStability, settings


class ArrivalStability:
    def __init__(self, after_ns, cfg=None):
        self.cfg = cfg or settings()
        self.after_ns = after_ns
        self.pose = PoseStability(self.cfg)
        self.pose.reset(after_ns)
        self.odom = deque(maxlen=128)
        self.last_stamp = 0
        self.last_received = None
        self.candidate_at = None
        self.candidate_ns = None
        self.resets = 0

    def observe_odom(self, stamp_ns, received, x, y, yaw):
        if (stamp_ns < self.after_ns or stamp_ns <= self.last_stamp or
                not all(math.isfinite(v) for v in (received, x, y, yaw)) or
                (self.last_received is not None and received <= self.last_received)):
            return
        gap = (self.last_received is not None and received-self.last_received >
               self.cfg['stationary_maximum_feedback_gap_s'])
        self.last_stamp, self.last_received = stamp_ns, received
        # Keep stop evidence covering at least 0.3 s, independently of the
        # longer AMCL window. Any renewed motion restarts BOTH clocks.
        cutoff = received-self.cfg['stationary_minimum_s']
        while len(self.odom) > 1 and self.odom[1][0] <= cutoff:
            self.odom.popleft()
        moved = any(
            math.hypot(px-x, py-y) >= self.cfg['stationary_position_tolerance_m'] or
            abs(math.atan2(math.sin(angle-yaw), math.cos(angle-yaw))) >=
            self.cfg['stationary_yaw_tolerance_rad']
            for _, px, py, angle in self.odom)
        if gap or moved:
            self.odom.clear()
            self.candidate_at = None
            self.candidate_ns = None
            self.pose.reset(stamp_ns)
            self.resets += 1
        if self.candidate_at is None:
            # Provisional stop: do not wait for the 0.3 s window before
            # starting the 0.5 s AMCL window. Later samples must prove it.
            self.candidate_at, self.candidate_ns = received, stamp_ns
            self.pose.reset(stamp_ns)
        self.odom.append((received, x, y, yaw))

    def observe_pose(self, stamp_ns, received, x, y, yaw):
        if self.candidate_at is not None and received >= self.candidate_at:
            self.pose.observe(stamp_ns, received, x, y, yaw)

    def status(self, now):
        stopped = bool(
            len(self.odom) >= 2 and
            0 <= now-self.odom[-1][0] <= self.cfg['stationary_maximum_feedback_gap_s'] and
            self.odom[-1][0]-self.odom[0][0] >= self.cfg['stationary_minimum_s']-1e-6)
        pose_stable = self.pose.stable(now)
        return dict(stable=stopped and pose_stable, odometry_stopped=stopped,
                    estimate_stable=pose_stable, resets=self.resets,
                    stop_candidate_monotonic=self.candidate_at,
                    odometry_span_s=(self.odom[-1][0]-self.odom[0][0]) if self.odom else 0.,
                    estimate_span_s=(self.pose.history[-1][0]-self.pose.history[0][0])
                    if self.pose.history else 0., estimates=len(self.pose.history))

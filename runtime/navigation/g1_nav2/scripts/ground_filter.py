"""Indoor ground fitting and conservative, stationary-only recalibration."""
from collections import deque
import math
import numpy as np


def floor_fit(points):
    # MID360 on this robot has +z down. Reject vertical planes.
    radius = np.linalg.norm(points, axis=1)
    p = points[(radius > .8) & (radius < 4) & (points[:, 2] > .5)]
    if len(p) < 300:
        return None
    rng = np.random.default_rng(7)
    if len(p) > 6000:
        p = p[rng.choice(len(p), 6000, replace=False)]
    best = None
    for _ in range(50):
        s = p[rng.choice(len(p), 3, replace=False)]
        n = np.cross(s[1]-s[0], s[2]-s[0])
        length = np.linalg.norm(n)
        if length < 1e-6:
            continue
        n /= length
        if n[2] < 0:
            n = -n
        if n[2] < .9:
            continue
        d = -float(n@s[0])
        if not .8 < -d < 1.7:
            continue
        mask = np.abs(p@n+d) < .035
        count = int(mask.sum())
        if best is None or count > best[0]:
            best = (count, mask)
    if best is None or best[0] < 300:
        return None
    inliers = p[best[1]]
    center = inliers.mean(axis=0)
    _, _, v = np.linalg.svd(inliers-center, full_matrices=False)
    n = v[-1]
    if n[2] < 0:
        n = -n
    d = -float(n@center)
    if n[2] < .9 or not .8 < -d < 1.7:
        return None
    up = -n
    front = np.array([1., 0., 0.])
    front -= (front@up)*up
    front /= np.linalg.norm(front)
    left = np.cross(up, front)
    return np.stack([front, left, up]), -d


def valid_calibration(candidate):
    try:
        rotation, height = candidate
        rotation = np.asarray(rotation, dtype=float)
        return (rotation.shape == (3, 3) and np.isfinite(rotation).all()
            and math.isfinite(height) and .8 < height < 1.7
            and np.allclose(rotation@rotation.T, np.eye(3), atol=1e-5)
            and abs(np.linalg.det(rotation)-1) < 1e-5)
    except (TypeError, ValueError):
        return False


def tilt_degrees(first, second):
    return math.degrees(math.acos(float(np.clip(first[2]@second[2], -1., 1.))))


class StationaryGroundCalibration:
    """No motion control. Suspend scans once a changed ground is detected.

    Three stable fits one second apart are required before changing the plane.
    An existing motion bridge will latch on missing scan data; this module
    never rearms it. Odometry origin, clock conversion and AMCL are untouched.
    """
    def __init__(self):
        self.current = None
        self.history = deque()
        self.pending = []
        self.last_fit = -math.inf
        self.blocked = False
        self.state = 'initial'
        self.updates = 0

    def initialize(self, candidate):
        if not valid_calibration(candidate):
            raise ValueError('invalid initial ground calibration')
        self.current = (np.array(candidate[0], copy=True), float(candidate[1]))
        self.pending.clear()
        self.blocked = False
        self.state = 'ready'

    def observe_motion(self, now, x, y, yaw):
        if not all(math.isfinite(v) for v in (now, x, y, yaw)):
            return
        if self.history and now <= self.history[-1][0]:
            self.history.clear()
            self.pending.clear()
        self.history.append((now, x, y, yaw))
        while self.history and self.history[0][0] < now-3.2:
            self.history.popleft()

    def stationary(self, now):
        if len(self.history) < 20 or not 0 <= now-self.history[-1][0] <= .5:
            return False
        if self.history[-1][0]-self.history[0][0] < 3.:
            return False
        _, x, y, yaw = self.history[-1]
        return all(math.hypot(px-x, py-y) < .02 and
            abs(math.atan2(math.sin(pa-yaw), math.cos(pa-yaw))) < .03
            for _, px, py, pa in self.history)

    def should_fit(self, now):
        if self.current is None or not self.stationary(now):
            self.pending.clear()
            return False
        if now-self.last_fit < 1.:
            return False
        self.last_fit = now
        return True

    def consider(self, candidate, now):
        if not self.stationary(now):
            self.pending.clear()
            return False
        if not valid_calibration(candidate):
            self.pending.clear()
            self.state = 'ground_unobserved' if not self.blocked else 'waiting_for_ground'
            return False
        rotation, height = np.asarray(candidate[0]), float(candidate[1])
        old_rotation, old_height = self.current
        tilt = tilt_degrees(old_rotation, rotation)
        difference = abs(height-old_height)
        if tilt < 1. and difference < .02:
            self.pending.clear()
            self.blocked = False
            self.state = 'ready'
            return False
        self.blocked = True
        if tilt > 10. or difference > .15:
            self.pending.clear()
            self.state = 'ground_change_exceeds_bounds'
            return False
        self.state = 'confirming_ground_change'
        if self.pending:
            previous_time, previous_rotation, previous_height = self.pending[-1]
            if (now-previous_time > 1.6 or tilt_degrees(previous_rotation, rotation) > .5
                    or abs(previous_height-height) > .015):
                self.pending.clear()
            elif now-previous_time < .9:
                return False
        self.pending.append((now, rotation.copy(), height))
        if len(self.pending) < 3:
            return False
        # Every candidate must agree, not just consecutive pairs.
        if any(tilt_degrees(r, rotation) > .5 or abs(h-height) > .015
               for _, r, h in self.pending):
            self.pending = [self.pending[-1]]
            return False
        average = np.mean([r for _, r, _ in self.pending], axis=0)
        u, _, vh = np.linalg.svd(average)
        updated_rotation = u@vh
        if np.linalg.det(updated_rotation) < 0:
            u[:, -1] *= -1
            updated_rotation = u@vh
        updated = (updated_rotation, float(np.median([h for _, _, h in self.pending])))
        self.initialize(updated)
        self.updates += 1
        return True

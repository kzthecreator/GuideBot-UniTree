"""Integration-only navigation lease; stdlib, works in host and container."""
import json
import math
import time


def require_lease(path, run, now=None):
    try:
        lease = json.loads(path.read_text())
        expires = lease.get('expires')
        valid = (lease.get('run') == run and type(expires) in (int,float)
                 and math.isfinite(expires) and expires > (time.time() if now is None else now))
    except (OSError, ValueError, TypeError, AttributeError):
        valid = False
    if not valid:
        raise RuntimeError('Voice tour lease expired; stop navigation')


class TurnProgress:
    """Stop a commanded turn if odometry does not progress; no ROS or robot I/O."""
    def __init__(self, timeout=8., translation=.03, rotation=.04):
        self.timeout, self.translation, self.rotation = timeout, translation, rotation
        self.reference = self.last_progress = None

    def check(self, now, x, y, yaw, commanded):
        pose = (x, y, yaw)
        if not commanded or self.reference is None:
            self.reference, self.last_progress = pose, now
            return
        dx, dy = x-self.reference[0], y-self.reference[1]
        angle = abs(math.atan2(math.sin(yaw-self.reference[2]), math.cos(yaw-self.reference[2])))
        if math.hypot(dx,dy) >= self.translation or angle >= self.rotation:
            self.reference, self.last_progress = pose, now
        elif now-self.last_progress >= self.timeout:
            raise RuntimeError('alignment made no odometry progress for 8 seconds; stopped')

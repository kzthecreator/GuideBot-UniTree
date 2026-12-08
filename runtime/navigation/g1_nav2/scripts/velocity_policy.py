"""Bounded command acceptance, independent of ROS and hardware."""
import math


class VelocityPolicy:
    def __init__(self, max_forward=.1, max_turn=.2, timeout=.25, snap_forward_cap=False):
        self.max_forward = max_forward
        self.max_turn = max_turn
        self.timeout = timeout
        self.snap_forward_cap = snap_forward_cap
        self.last_seq = -1
        self.last_stamp = None
        self.velocity = (0., 0., 0.)
        self.fault = None

    def accept(self, packet, now):
        if self.fault:
            return False
        try:
            seq = packet['seq']
            stamp = packet['monotonic_ns'] / 1e9
            values = packet['velocity']
            if type(seq) is not int or seq <= self.last_seq:
                raise ValueError('reordered_sequence')
            if len(values) != 3 or any(type(v) not in (int, float) for v in values):
                raise ValueError('invalid_velocity')
            if not math.isfinite(stamp) or not all(math.isfinite(v) for v in values):
                raise ValueError('nonfinite_command')
            if not 0 <= now-stamp <= self.timeout:
                raise ValueError('stale_or_future_command')
            if abs(values[1]) > 1e-6:
                raise ValueError('lateral_velocity_not_validated')
            # Reverse motion is disabled until rear perception has been checked.
            self.velocity = (max(0., min(self.max_forward, values[0])), 0.,
                             max(-self.max_turn, min(self.max_turn, values[2])))
            # Explicit trial option: normalize only a <=0.001m/s discrepancy
            # at the cap. Never boost arbitrary low, zero or reverse commands.
            if self.snap_forward_cap and self.max_forward-.001 <= self.velocity[0] <= self.max_forward:
                self.velocity = (self.max_forward, self.velocity[1], self.velocity[2])
            self.last_seq, self.last_stamp = seq, stamp
            return True
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            self.fault = str(exc)
            self.velocity = (0., 0., 0.)
            return False

    def output(self, now):
        if self.fault or self.last_stamp is None or now-self.last_stamp > self.timeout:
            return (0., 0., 0.)
        return self.velocity

"""Independent operator enable and telemetry-freshness gate."""
import math


HEALTH_LIMITS = {'odom_ns': .5, 'scan_ns': .5, 'localization_ns': 5., 'tf_ns': .5}


def health_error(health, now):
    if not isinstance(health, dict) or health.get('localization_ok') is not True:
        return 'localization_unconfirmed'
    for key, limit in HEALTH_LIMITS.items():
        stamp = health.get(key)
        if type(stamp) is not int or stamp <= 0:
            return key+'_missing'
        age = now-stamp/1e9
        if not math.isfinite(age) or not 0 <= age <= limit:
            return key+'_stale'
    return None


class MotionInterlock:
    def __init__(self):
        self.was_armed = False
        self.armed_since = None
        self.active = False
        self.needs_rearm = False
        self.rearm_reason = None

    def check(self, armed, health, command_stamp, now, localization_resume=False):
        if not armed:
            self.was_armed = self.active = self.needs_rearm = False
            self.armed_since = None
            self.rearm_reason = None
            return 'operator_disabled'
        if not self.was_armed:
            self.was_armed = True
            self.armed_since = now
        if self.needs_rearm:
            if (localization_resume and self.rearm_reason == 'localization_unconfirmed'
                    and health_error(health, now) is None
                    and command_stamp is not None and 0 <= now-command_stamp <= .25):
                self.needs_rearm = False
                self.rearm_reason = None
                self.armed_since = command_stamp
                return 'waiting_for_post_enable_command'
            return 'operator_rearm_required'
        reason = health_error(health, now)
        if reason:
            self.needs_rearm = True
            self.rearm_reason = reason
            self.active = False
            return reason
        if command_stamp is None or command_stamp <= self.armed_since:
            return 'waiting_for_post_enable_command'
        if now-command_stamp > .25:
            if self.active:
                self.needs_rearm = True
            return 'command_timeout'
        self.active = True
        return None

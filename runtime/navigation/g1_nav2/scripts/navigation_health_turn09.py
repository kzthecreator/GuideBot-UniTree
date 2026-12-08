"""Tour09 health diagnostics; preserve the existing freshness/stop limits."""
import json
import time

from rclpy.time import Time
from tf2_ros import TransformException

from motion_interlock import health_error
from navigation_health import NavigationHealth as BaseNavigationHealth


class NavigationHealth(BaseNavigationHealth):
    def __init__(self, node):
        self.rejections = {}
        self.last_health_warning = -1e30
        self.last_failure = None
        super().__init__(node)

    def stamp(self, header, key, frame, limit):
        accepted = super().stamp(header, key, frame, limit)
        if accepted:
            self.rejections.pop(key, None)
        else:
            source = header.stamp.sec*1000000000+header.stamp.nanosec
            self.rejections[key] = dict(
                frame=header.frame_id, expected_frame=frame,
                source_ns=source,
                age_s=round((self.node.get_clock().now().nanoseconds-source)/1e9, 6),
                limit_s=limit)
        return accepted

    def snapshot(self):
        tf_error = None
        try:
            transform = self.buffer.lookup_transform('map', 'base_link', Time())
            self.stamp(transform.header, 'tf_ns', 'map', .5)
        except TransformException as exc:
            self.stamps.pop('tf_ns', None)
            tf_error = str(exc)
        now = time.monotonic()
        result = dict(self.stamps, localization_ok=self.localization_ok)
        reason = health_error(result, now)
        if reason:
            details = dict(
                reason=reason,
                ages_s={key: round(now-stamp/1e9, 6)
                        for key, stamp in self.stamps.items()},
                rejected=dict(self.rejections), tf_error=tf_error,
                localization=dict(self.localization_details))
            self.last_failure = details
            if now-self.last_health_warning >= 1.:
                self.last_health_warning = now
                self.node.get_logger().warning('health_detail '+json.dumps(details))
        return result

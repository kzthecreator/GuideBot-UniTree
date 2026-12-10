"""Tour09 health diagnostics; preserve the existing freshness/stop limits."""
import json
import time
import threading

import rclpy
from rclpy.executors import SingleThreadedExecutor

from rclpy.time import Time
from tf2_ros import TransformException

from motion_interlock import health_error
from navigation_health import NavigationHealth as BaseNavigationHealth


class NavigationHealth(BaseNavigationHealth):
    def __init__(self, node, *, independent=True):
        self.independent=independent
        self.thread=None
        self.lock = threading.RLock()
        self.closing = False
        self.monitor_error = None
        self.rejections = {}
        self.last_health_warning = -1e30
        self.last_failure = None
        # Health callbacks must not wait for the control/geometry executor.
        # A separate node avoids spinning the same node in two executors.
        monitor=(rclpy.create_node(node.get_name()+'_health',context=node.context,
                                  namespace=node.get_namespace(),use_global_arguments=False) if independent else node)
        try:
            super().__init__(monitor)
            if not independent:return
            self.executor=SingleThreadedExecutor(context=node.context)
            self.executor.add_node(monitor)
            self.thread=threading.Thread(target=self._spin,name='navigation-health',daemon=True)
            self.thread.start()
        except BaseException:
            if independent:monitor.destroy_node()
            raise

    def _spin(self):
        try:self.executor.spin()
        except Exception as error:
            if not self.closing:
                with self.lock:self.monitor_error=type(error).__name__+': '+str(error)
        finally:
            if not self.closing:
                with self.lock:self.monitor_error=self.monitor_error or 'Health executor stopped'

    def close(self):
        if self.closing:return
        self.closing=True
        if not self.independent:return
        self.executor.shutdown(timeout_sec=2.)
        self.thread.join(2.)
        if self.thread.is_alive():raise RuntimeError('Navigation health executor did not stop')
        self.node.destroy_node()

    def odom(self,message):
        with self.lock:return super().odom(message)

    def scan(self,message):
        with self.lock:return super().scan(message)

    def localization(self,message):
        with self.lock:return super().localization(message)


    def stamp(self, header, key, frame, limit):
        with self.lock:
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
        with self.lock:
            tf_error = None
            try:
                transform = self.buffer.lookup_transform('map', 'base_link', Time())
                self.stamp(transform.header, 'tf_ns', 'map', .5)
            except TransformException as exc:
                self.stamps.pop('tf_ns', None)
                tf_error = str(exc)
            now = time.monotonic()
            if self.monitor_error:
                # Thread failure must fail closed, not reuse a previous healthy result.
                self.stamps.clear()
            result = dict(self.stamps, localization_ok=self.localization_ok and not self.monitor_error)
            reason = health_error(result, now)
            if reason:
                details = dict(
                    reason=reason,
                    ages_s={key: round(now-stamp/1e9, 6)
                            for key, stamp in self.stamps.items()},
                    rejected=dict(self.rejections), tf_error=tf_error,
                    localization=dict(self.localization_details))
                edges={}
                for parent,child in [('map','odom'),('odom','base_link')]:
                    try:
                        tf=self.buffer.lookup_transform(parent,child,Time())
                        source=tf.header.stamp.sec*1000000000+tf.header.stamp.nanosec
                        edges[parent+'->'+child]=dict(source_ns=source,
                            age_s=round((self.node.get_clock().now().nanoseconds-source)/1e9,6))
                    except TransformException as error:edges[parent+'->'+child]=dict(error=str(error))
                details.update(tf_edges=edges,monitor_error=self.monitor_error,
                               monitor_thread_alive=self.thread.is_alive() if self.thread else None)
                self.last_failure = details
                if now-self.last_health_warning >= 1.:
                    self.last_health_warning = now
                    self.node.get_logger().warning('health_detail '+json.dumps(details))
            return result

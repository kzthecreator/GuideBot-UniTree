#!/usr/bin/env python3
"""Final velocity guard before the G1 bridge (new file, no hardware publisher).

turn3 variant (2026-11-27): while the forward stop box is occupied, the
forward component is stripped and the requested rotation is kept, instead of
zeroing the whole command. The turn variant passed only pure rotation, so
MPPI's "creep forward + turn" mixes were zeroed outright and the robot stood
still in front of a table leg 0.63m away until the progress checker failed.
Turning in place cannot reduce clearance: every scan point is >= range_min
(0.50m, hard blind zone) and the body sweep radius is 0.46m, so the rotation
is passed only while the nearest point stays beyond turn_min_clearance
(0.50m). Anything closer, and translation into the box, still stops.

turn4 variant (2026-11-27): the same "keep the turn" rule now also covers the
gait-floor deadband. A near-goal MPPI mix of 0 < vx < 0.04 with a real wz used
to be zeroed to (0, 0): the deadband sets out_vx=0 and the angular is scaled by
out_vx/vx, so the robot could not rotate onto the goal heading. The p1 stop of
run 20261127_152409 logged guard output (0, 0) with blocked=false and no
obstacle in the corridor for ~100 s, aborting on the progress checker every
20 s. Rotation is now kept under the same nearest-point gate; translation
stays 0.

Chain: velocity_smoother -> /guidebot/nav2/cmd_vel -> this node ->
/guidebot/nav2/guard_cmd_vel -> velocity consumer / host bridge.

Three jobs:
1. emergency stop when a scan point is inside the forward stop box
   (the scan has no data under 0.5m, so the box must sit above that);
2. limit speed to what the swept forward arc can still brake for, and
   slow down linearly inside the 2.2m approach zone;
3. G1 gait floor: forward speed is either 0 or >= 0.2m/s, because the robot
   does not step for smaller commands.

Fail-safe: stale scan, stale command, missing transform, or any exception
publishes zero. No reverse, no lateral, no automatic retries.
"""
import json
import math
import time

import rclpy
from rclpy.duration import Duration
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy, qos_profile_sensor_data
from rclpy.time import Time
from geometry_msgs.msg import Twist
from sensor_msgs.msg import LaserScan
from std_msgs.msg import String
from tf2_ros import Buffer, TransformListener


def braking_cap(distance, deceleration, reaction_time):
    """Max speed whose reaction travel plus braking distance fits distance."""
    if (not math.isfinite(deceleration) or deceleration <= 0
            or not math.isfinite(reaction_time) or reaction_time < 0):
        raise ValueError('invalid braking parameters')
    if math.isinf(distance):
        return math.inf
    distance = max(0.0, distance)
    latency = deceleration * reaction_time
    return math.sqrt(latency * latency + 2.0 * deceleration * distance) - latency


def swept_distance(points, linear, angular, horizon, radius):
    """Travel along the commanded arc until the footprint first hits a point.

    Same geometry as the reference G1 nav3d obstacle_guard, pure Python so the
    node adds no dependency. Returns inf when nothing is on the swept arc.
    """
    if (not math.isfinite(linear) or not math.isfinite(angular)
            or not math.isfinite(horizon) or not math.isfinite(radius)
            or horizon <= 0 or radius <= 0):
        raise ValueError('invalid sweep parameters')
    if linear < 0:
        linear = 0.0
    inside = any(x * x + y * y <= radius * radius for x, y in points)
    if linear <= 1e-8:
        return 0.0 if inside else math.inf
    best = math.inf
    curvature = angular / linear
    if abs(curvature) < 1e-5:
        for x, y in points:
            if abs(y) <= radius:
                half = math.sqrt(max(0.0, radius * radius - y * y))
                distance = max(0.0, x - half)
                if x + half >= 0.0 and distance <= horizon:
                    best = min(best, distance)
    else:
        signed_radius = 1.0 / curvature
        orbit = abs(signed_radius)
        for x, y in points:
            rx, ry = x, y - signed_radius
            norm = math.hypot(rx, ry)
            if norm <= 1e-12 or abs(norm - orbit) > radius:
                continue
            cosine = (orbit * orbit + norm * norm - radius * radius) / (2.0 * orbit * norm)
            half = math.acos(max(-1.0, min(1.0, cosine)))
            phase = (math.copysign(1.0, curvature) * math.atan2(
                signed_radius * x, signed_radius * (signed_radius - y))) % (2.0 * math.pi)
            distance = max(0.0, phase - half) / abs(curvature)
            if distance <= horizon:
                best = min(best, distance)
    if inside:
        return 0.0
    return best


class VelocityGuard(Node):
    def __init__(self):
        super().__init__('velocity_guard')
        defaults = dict(
            input_topic='/guidebot/nav2/cmd_vel',
            output_topic='/guidebot/nav2/guard_cmd_vel',
            status_topic='/guidebot/nav2/guard_status',
            scan_topic='/scan',
            publish_rate=20.0, max_linear=0.4, max_angular=0.8,
            emergency_zone=0.65, slow_zone=2.2, guard_half_width=0.40,
            obstacle_deceleration=0.5, obstacle_reaction_time=0.5,
            obstacle_timeout=1.0, command_timeout=0.5, resume_hold=0.5,
            gait_floor_enabled=True, gait_floor_speed=0.2,
            gait_floor_min_request=0.04, gait_floor_max_angular=0.6,
            approach_slow_enabled=True, previous_command_window=0.6,
            turn_min_clearance=0.50)
        self.p = {key: self.declare_parameter(key, value).value
                  for key, value in defaults.items()}
        numeric = ('publish_rate', 'max_linear', 'max_angular', 'emergency_zone',
                   'slow_zone', 'guard_half_width', 'obstacle_deceleration',
                   'obstacle_reaction_time', 'obstacle_timeout', 'command_timeout',
                   'resume_hold', 'gait_floor_speed', 'gait_floor_min_request',
                   'gait_floor_max_angular', 'previous_command_window',
                   'turn_min_clearance')
        if any(not math.isfinite(float(self.p[key])) or float(self.p[key]) < 0
               for key in numeric):
            raise ValueError('guard parameters must be finite and non-negative')
        if not 0.0 < self.p['emergency_zone'] < self.p['slow_zone']:
            raise ValueError('emergency_zone must be inside slow_zone')
        if self.p['publish_rate'] <= 0:
            raise ValueError('publish_rate must be positive')

        command_qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                                 durability=DurabilityPolicy.VOLATILE)
        self.pub = self.create_publisher(Twist, self.p['output_topic'], command_qos)
        self.status_pub = self.create_publisher(String, self.p['status_topic'], 1)
        self.create_subscription(Twist, self.p['input_topic'], self.receive_command,
                                 command_qos)
        self.create_subscription(LaserScan, self.p['scan_topic'], self.receive_scan,
                                 qos_profile_sensor_data)
        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.command = Twist()
        self.command_time = None
        self.points = None
        self.scan_time = None
        self.blocked_until = 0.0
        self.previous = None
        self.previous_time = 0.0
        self.state = dict(blocked=True, reason='waiting_data', points=0,
                          min_distance=math.inf, cap=math.inf)
        self.last_report = 0.0
        self.create_timer(1.0 / self.p['publish_rate'], self.tick)
        self.get_logger().info('velocity_guard %s -> %s %s' % (
            self.p['input_topic'], self.p['output_topic'],
            json.dumps({key: self.p[key] for key in sorted(self.p)},
                       default=str)))

    def receive_command(self, msg):
        values = (msg.linear.x, msg.linear.y, msg.linear.z,
                  msg.angular.x, msg.angular.y, msg.angular.z)
        if not all(math.isfinite(value) for value in values):
            self.command_time = None
            return
        self.command = msg
        self.command_time = time.monotonic()

    def scan_points(self, msg):
        if not msg.ranges:
            return []
        increment = msg.angle_increment
        if not math.isfinite(increment) or increment == 0:
            raise ValueError('invalid angle_increment')
        minimum = max(0.0, msg.range_min) if math.isfinite(msg.range_min) else 0.0
        maximum = msg.range_max if math.isfinite(msg.range_max) else math.inf
        limit = self.p['slow_zone'] + self.p['guard_half_width']
        points = []
        for index, distance in enumerate(msg.ranges):
            if not math.isfinite(distance) or distance < minimum or distance > maximum:
                continue
            if distance > limit:
                continue
            angle = msg.angle_min + index * increment
            x, y = distance * math.cos(angle), distance * math.sin(angle)
            points.append((x, y))
        return points

    def in_base(self, points, frame, stamp):
        if frame == 'base_link':
            return points
        transform = None
        for when in (Time.from_msg(stamp), Time()):
            try:
                transform = self.tf_buffer.lookup_transform(
                    'base_link', frame, when, timeout=Duration(seconds=0.05))
                break
            except Exception:
                continue
        if transform is None:
            raise ValueError('no transform %s -> base_link' % frame)
        t, q = transform.transform.translation, transform.transform.rotation
        yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y),
                         1.0 - 2.0 * (q.y * q.y + q.z * q.z))
        c, s = math.cos(yaw), math.sin(yaw)
        return [(c * x - s * y + t.x, s * x + c * y + t.y) for x, y in points]

    def receive_scan(self, msg):
        try:
            self.points = self.in_base(self.scan_points(msg), msg.header.frame_id,
                                       msg.header.stamp)
            self.scan_time = time.monotonic()
        except ValueError:
            self.points = None
            self.scan_time = None

    def stop(self, reason, now):
        if reason in ('blocked_obstacle', 'obstacle_inside_footprint'):
            self.blocked_until = now + self.p['resume_hold']
        self.state = dict(blocked=True, reason=reason, points=len(self.points or ()),
                          min_distance=self.state.get('min_distance', math.inf),
                          cap=0.0)
        return Twist()

    def guarded(self, now):
        scan_age = math.inf if self.scan_time is None else now - self.scan_time
        command_age = math.inf if self.command_time is None else now - self.command_time
        if self.points is None or scan_age > self.p['obstacle_timeout']:
            return self.stop('scan_stale', now)
        if command_age > self.p['command_timeout']:
            return self.stop('command_stale', now)
        request = self.command
        vx = max(0.0, float(request.linear.x))
        wz = max(-self.p['max_angular'], min(self.p['max_angular'],
                                             float(request.angular.z)))
        emergency = self.p['emergency_zone']
        half_width = self.p['guard_half_width']
        immediate = any(0.05 < x <= emergency and abs(y) < half_width
                        for x, y in self.points)
        inside = any(x * x + y * y <= half_width * half_width for x, y in self.points)
        if inside:
            return self.stop('obstacle_inside_footprint', now)
        if immediate:
            # turn3: strip the forward component, keep the rotation, so
            # MPPI's forward+turn mixes still rotate the robot out of the
            # pocket instead of being zeroed. Safe because rotation cannot
            # reduce radial clearance (scan floor > body sweep); the
            # turn_min_clearance check enforces that invariant at runtime.
            if abs(wz) > 1e-3:
                nearest = min(math.hypot(x, y) for x, y in self.points)
                if nearest >= self.p['turn_min_clearance']:
                    out = Twist()
                    out.angular.z = wz
                    self.state = dict(blocked=False, reason='', points=len(self.points),
                                      min_distance=nearest, cap=0.0, promoted=False,
                                      action='yield_turn',
                                      request=[vx, wz], output=[0.0, wz])
                    return out
            return self.stop('blocked_obstacle', now)
        if now < self.blocked_until:
            return self.stop('obstacle_resume_hold', now)
        motions = [(vx, wz)]
        if (self.previous is not None and self.previous[0] > 0.05
                and now - self.previous_time < self.p['previous_command_window']
                and abs(self.previous[1] * vx - wz * self.previous[0]) > 1e-5):
            for ratio in (0.25, 0.5, 0.75):
                motions.append((self.previous[0] * (1.0 - ratio) + vx * ratio,
                                self.previous[1] * (1.0 - ratio) + wz * ratio))
        distance = min(swept_distance(self.points, linear, angular,
                                      self.p['slow_zone'], half_width)
                       for linear, angular in motions)
        if distance <= 0.0:
            return self.stop('blocked_obstacle', now)
        cap = braking_cap(distance, self.p['obstacle_deceleration'],
                          self.p['obstacle_reaction_time'])
        if self.p['approach_slow_enabled'] and math.isfinite(distance):
            span = self.p['slow_zone'] - emergency
            approach = (self.p['gait_floor_speed'] if span <= 0 else
                        max(self.p['gait_floor_speed'],
                            self.p['max_linear'] * (distance - emergency) / span))
            cap = min(cap, approach)
        cap = min(cap, self.p['max_linear'])
        out = Twist()
        promoted = False
        floor = self.p['gait_floor_speed']
        if vx <= 0.0:
            out_vx = 0.0
        elif vx < self.p['gait_floor_min_request']:
            # turn4: the forward deadband used to also kill the turn (the
            # angular is scaled by out_vx/vx=0), deadlocking near-goal
            # alignment at (0, 0). Keep the turn under the same clearance
            # gate the blocked-case yield uses; translation stays 0.
            if abs(wz) > 1e-3 and self.points:
                nearest = min(math.hypot(x, y) for x, y in self.points)
                if nearest >= self.p['turn_min_clearance']:
                    out.angular.z = wz
                    self.state = dict(blocked=False, reason='', points=len(self.points),
                                      min_distance=nearest, cap=cap, promoted=False,
                                      action='yield_turn_deadband',
                                      request=[vx, wz], output=[0.0, wz])
                    return out
            out_vx = 0.0
        elif self.p['gait_floor_enabled'] and vx < floor:
            if cap >= floor and abs(wz) <= self.p['gait_floor_max_angular']:
                out_vx, promoted = floor, True
            else:
                out_vx = 0.0
        else:
            out_vx = min(vx, cap)
            if self.p['gait_floor_enabled'] and out_vx < floor:
                out_vx = 0.0
        if vx > 1e-6 and out_vx < vx:
            out.angular.z = wz * (out_vx / vx)
        elif vx <= 1e-6:
            out.angular.z = wz
        else:
            out.angular.z = wz
        out.linear.x = float(out_vx)
        self.state = dict(blocked=out_vx == 0.0 and wz == 0.0, reason='',
                          points=len(self.points), min_distance=distance, cap=cap,
                          promoted=promoted, request=[vx, wz],
                          output=[out.linear.x, out.angular.z])
        return out

    def tick(self):
        now = time.monotonic()
        try:
            output = self.guarded(now)
        except Exception as exc:  # fail-safe: any guard bug stops the robot
            output = Twist()
            self.state = dict(blocked=True, reason='guard_error: %s' % exc,
                              points=len(self.points or ()), min_distance=math.inf,
                              cap=0.0)
        self.pub.publish(output)
        if self.state.get('output') is None:
            self.state['output'] = [output.linear.x, output.angular.z]
        if self.state.get('request') is None:
            self.state['request'] = None
        self.previous = (output.linear.x, output.angular.z)
        self.previous_time = now
        if now - self.last_report >= 1.0:
            self.last_report = now
            report = dict(monotonic=round(now, 3),
                          scan_age=(None if self.scan_time is None
                                    else round(now - self.scan_time, 3)),
                          command_age=(None if self.command_time is None
                                       else round(now - self.command_time, 3)),
                          blocked_until=round(max(0.0, self.blocked_until - now), 3),
                          **{key: value for key, value in self.state.items()
                             if key != 'request'})
            report = {key: (None if isinstance(value, float) and not math.isfinite(value)
                            else value) for key, value in report.items()}
            self.get_logger().info(json.dumps(report))
            status = String()
            status.data = json.dumps(report, allow_nan=False)
            self.status_pub.publish(status)


def main():
    rclpy.init()
    node = VelocityGuard()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        try:
            node.pub.publish(Twist())
        except Exception:
            pass
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()

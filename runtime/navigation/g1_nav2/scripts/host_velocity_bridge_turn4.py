#!/usr/bin/env python3
"""Foxy G1 velocity adapter with an in-place turn floor. Dry-run creates NO publisher.

Turn-floor variant of host_velocity_bridge.py (new file). The G1 ignores
pure-rotation requests below its gait threshold: a 60s trial with wz up to
0.136 rad/s left the yaw unchanged. When the command is a pure rotation and
0.005 <= |wz| < --turn-floor, wz is promoted to +/-turn-floor (same direction,
vx stays 0). The guard's emergency model is unchanged: a pure rotation does
not reduce radial clearance, and the forward/braking cap still gates vx.
Live use requires --live --expected-fsm N and prior on-site verification.
No FSM switching, stand-up requests, or automatic retries after API errors.

turn2 (2026-11-26): promotion lower bound 0.04 -> 0.005. Measured: during the
final yaw alignment Nav2 stabilized wz around 0.026, below the old 0.04 floor,
so the G1 never rotated, AMCL got no motion, and the stack tripped
localization_ns_stale. Any nonzero pure-rotation request now engages the gait
floor; everything else is byte-identical to host_velocity_bridge_turn.py.

turn3 (2026-11-27): --max-forward gains the .8 choice for the 06_speed stack.
Policy, interlock and everything else are byte-identical to turn2; turn2 still
rejects .8, so the 05 stack can never be driven above its 0.4 envelope.

turn4 (2026-11-29): --turn-floor accepts up to 1.0 (default .6) so the tour can
promote the 0.2 rad/s align command to 0.8 rad/s. That validation range and the
default are the only changes; policy, interlock and everything else are
byte-identical to turn3. The 07_turn stack (gait floor 0.3) is built for it.
"""
import math

import argparse
import json
import os
import signal
import socket
import stat
import time
import tempfile

import rclpy
from rclpy.node import Node
from unitree_api.msg import Request, Response
from velocity_policy import VelocityPolicy
from motion_interlock import MotionInterlock, health_error
from bridge_handoff import worker_done, publish_handoff


class Bridge(Node):
    def __init__(self, args, sock):
        super().__init__('guidebot_g1_velocity_bridge')
        self.args, self.sock = args, sock
        self.policy = VelocityPolicy(max_forward=args.max_forward,
                                     max_turn=max(.2, args.turn_floor),
                                     snap_forward_cap=args.snap_forward_cap)
        self.interlock = MotionInterlock()
        self.health = None
        self.localization_resume = False
        self.enable_token = os.urandom(16).hex()
        self.publisher = None
        self.pending = {}
        self.fsm = None
        self.fsm_time = 0.
        self.ack_time = 0.
        self.last_query = 0.
        self.last_output = None
        self.last_reason = None
        self.last_report = 0.
        self.rpc_ready_since = None
        self.owned = False
        self.quiesced = False
        self.started = time.monotonic()
        self.counts = {'accepted': 0, 'rejected': 0, 'motion_requests': 0}
        if args.live:
            self.publisher = self.create_publisher(Request, '/api/sport/request', 10)
            self.response_subscription = self.create_subscription(
                Response, '/api/sport/response', self.response, 10)
        self.timer = self.create_timer(.05, self.tick)

    def event(self, **fields):
        print(json.dumps(dict(monotonic=time.monotonic(), live=self.args.live, **fields)), flush=True)
        if self.args.enable_file:
            state = dict(pid=os.getpid(), updated_monotonic=time.monotonic(),
                enable_token=self.enable_token, enable_file=self.args.enable_file,
                health_ready=health_error(self.health, time.monotonic()) is None,
                fsm=self.fsm, expected_fsm=self.args.expected_fsm,
                fault=self.policy.fault, live=self.args.live, stopped=bool(fields.get('stopped')))
            folder = os.path.dirname(os.path.abspath(self.args.enable_file))
            fd, temporary = tempfile.mkstemp(prefix='.bridge_state_', dir=folder)
            try:
                with os.fdopen(fd, 'w') as stream:
                    json.dump(state, stream)
                os.replace(temporary, self.args.enable_file+'.state.json')
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)

    def request(self, api, parameter):
        msg = Request()
        msg.header.identity.id = time.monotonic_ns()
        msg.header.identity.api_id = api
        msg.header.policy.noreply = False
        msg.parameter = json.dumps(parameter)
        self.pending[msg.header.identity.id] = (api, time.monotonic())
        self.publisher.publish(msg)

    def response(self, msg):
        if getattr(self, 'quiesced', False):
            return
        pending = self.pending.pop(msg.header.identity.id, None)
        if pending is None:
            return
        api, sent = pending
        now = time.monotonic()
        if msg.header.identity.api_id != api or msg.header.status.code != 0:
            self.policy.fault = 'api_response_error'
            self.event(error=self.policy.fault, api=api, status=msg.header.status.code)
            return
        if now-sent > .5:
            self.policy.fault = 'late_api_response'
            return
        if api == 7001:
            try:
                self.fsm = int(json.loads(msg.data)['data'])
                self.fsm_time = now
                if self.fsm != self.args.expected_fsm:
                    self.policy.fault = 'unexpected_fsm'
            except (ValueError, TypeError, KeyError):
                self.policy.fault = 'invalid_fsm_response'
        elif api == 7105:
            self.ack_time = now

    def send_velocity(self, velocity):
        if getattr(self, 'quiesced', False):
            return
        self.request(7105, {'velocity': list(velocity), 'duration': .2})
        self.counts['motion_requests'] += 1

    def handoff(self, armed):
        if self.quiesced:
            return True
        path = getattr(self.args, 'handoff_file', None)
        if (not path or armed or self.policy.fault or
                not worker_done(self.args.mission_status, self.args.run_tag)):
            return False
        # Worker done follows its final zero/flush. Latch silence before
        # publishing the receipt; neither future ticks nor finally may send.
        self.quiesced = True
        self.owned = False
        self.pending.clear()
        self.last_output = (0., 0., 0.)
        self.event(velocity=[0., 0., 0.], quiesced=True, worker_done=True)
        publish_handoff(path, self.args.run_tag)
        return True

    def shutdown_outputs(self):
        if self.owned and not self.quiesced and rclpy.ok():
            for _ in range(5):
                self.send_velocity((0., 0., 0.))
                rclpy.spin_once(self, timeout_sec=.03)

    def tick(self):
        now = time.monotonic()
        # Bound work per tick. Excess queue data expires by its sender timestamp.
        for _ in range(64):
            try:
                raw = self.sock.recv(4096)
            except BlockingIOError:
                break
            try:
                packet = json.loads(raw)
                # Timestamp after recv: sender may enqueue after tick's start.
                accepted = self.policy.accept(packet, time.monotonic())
                if accepted:
                    self.health = packet.get('health')
                    self.localization_resume = (packet.get('localization_resume') is True
                                                and not any(packet['velocity']))
            except (ValueError, TypeError, UnicodeDecodeError):
                self.policy.fault = 'invalid_json'
                accepted = False
            self.counts['accepted' if accepted else 'rejected'] += 1
        now = time.monotonic()
        output = self.policy.output(now)
        reason = self.policy.fault
        armed = False
        if self.args.enable_file:
            try:
                fd = os.open(self.args.enable_file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, 'r') as stream:
                    info = os.fstat(stream.fileno())
                    armed = (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                        and info.st_mode & 0o077 == 0 and stream.read(128).strip() == self.enable_token)
            except OSError:
                pass
        if getattr(self.args, 'handoff_file', None) and self.handoff(armed):
            return
        interlock_reason = self.interlock.check(
            armed, self.health, self.policy.last_stamp, now, self.localization_resume)
        if interlock_reason:
            output = (0., 0., 0.)
            reason = reason or interlock_reason
        elif (abs(output[0]) < 1e-6 and 0.005 <= abs(output[2]) < self.args.turn_floor):
            output = (0., 0., math.copysign(self.args.turn_floor, output[2]))
        if self.args.live:
            for request_id, (api, sent) in list(self.pending.items()):
                if now-sent > .5:
                    self.pending.pop(request_id)
                    self.policy.fault = 'api_timeout'
                    self.event(error='api_timeout', api=api, age=now-sent)
            # Discovery is asymmetric: seeing the request reader does not mean
            # our response reader is ready. Settle both directions before RPC.
            peers_ready = (self.publisher.get_subscription_count() > 0
                           and self.count_publishers('/api/sport/response') > 0)
            if not peers_ready:
                self.rpc_ready_since = None
            elif self.rpc_ready_since is None:
                self.rpc_ready_since = now
            rpc_ready = (self.rpc_ready_since is not None
                         and now-self.rpc_ready_since >= 2.)
            if (now-self.last_query >= .3 and not self.policy.fault
                    and rpc_ready):
                self.request(7001, {})
                self.last_query = now
            if self.fsm is None and now-self.started > 5 and not self.policy.fault:
                self.policy.fault = 'state_discovery_timeout'
            healthy = (not self.policy.fault and self.fsm == self.args.expected_fsm
                       and now-self.fsm_time < .6)
            if not healthy:
                output = (0., 0., 0.)
                reason = self.policy.fault or 'waiting_for_fsm'
            # First send and acknowledge zero before any nonzero output.
            if healthy and not self.owned and (armed or not getattr(self.args, 'defer_control', False)):
                output = (0., 0., 0.)
                self.send_velocity(output)
                self.owned = True
            elif self.owned:
                if now-self.ack_time > .5:
                    output = (0., 0., 0.)
                    reason = reason or 'waiting_for_velocity_ack'
                self.send_velocity(output)
        if output != self.last_output or reason != self.last_reason or now-self.last_report >= 1:
            self.event(velocity=list(output), fault=reason, operator_enabled=armed, counts=self.counts)
            self.last_output, self.last_report = output, now
            self.last_reason = reason


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--handoff-file')
    ap.add_argument('--mission-status')
    ap.add_argument('--run-tag')
    ap.add_argument('--socket', required=True)
    ap.add_argument('--duration', type=float, default=0)
    ap.add_argument('--max-forward', type=float, choices=[.1, .2, .4, .5, .8], default=.4,
                    help='forward cap; .8 only with the 06_speed/07_turn stacks')
    ap.add_argument('--live', action='store_true')
    ap.add_argument('--snap-forward-cap', action='store_true',
                    help='trial only: normalize values within 0.001m/s of forward cap')
    ap.add_argument('--expected-fsm', type=int)
    ap.add_argument('--turn-floor', type=float, default=.6,
                    help='promote pure-rotation wz in [0.005, floor) to +/-floor')
    ap.add_argument('--defer-control', action='store_true', help='Discover/query FSM while disarmed; do not send even zero velocity before enable')
    ap.add_argument('--enable-file', help='operator token file; required for live mode')
    args = ap.parse_args()
    if args.handoff_file and (not args.mission_status or not args.run_tag):
        ap.error('--handoff-file requires --mission-status and --run-tag')
    if not .2 <= args.turn_floor <= 1.0:
        ap.error('--turn-floor must be within 0.2..1.0')
    if args.live and (args.expected_fsm is None or not args.enable_file):
        ap.error('live mode requires --expected-fsm and --enable-file')
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    sock.bind(args.socket)  # Refuse duplicate bridge, never overwrite another socket.
    os.chmod(args.socket, 0o600)
    sock.setblocking(False)
    rclpy.init()
    node = Bridge(args, sock)
    stop_requested = False

    def request_stop(_signum, _frame):
        # Keep ROS alive until the final zero requests have been published.
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    node.event(started=True, motion_publisher_created=node.publisher is not None,
               snap_forward_cap=args.snap_forward_cap,
               enable_token=node.enable_token, enable_file=args.enable_file)
    end = time.monotonic()+args.duration if args.duration > 0 else float('inf')
    try:
        while rclpy.ok() and not stop_requested and time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=.05)
    except KeyboardInterrupt:
        pass
    finally:
        node.policy.fault = 'shutdown'
        node.timer.cancel()
        node.shutdown_outputs()
        node.event(stopped=True, counts=node.counts)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
        sock.close()
        os.unlink(args.socket)


if __name__ == '__main__':
    main()

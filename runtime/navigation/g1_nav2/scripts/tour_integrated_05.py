#!/usr/bin/env python3
"""Tour070401: rolling odom audience targets and protected arrival refinement.

05 uses an independent audience_yaw, never waits for a new arrival scan window,
and disables next-leg prealignment during the presentation dwell.
The following inherited notes describe the historical navigation implementation.

Full copy of tourtest11.py. The crowd-facing arrival turn uses tourtest11's
behaviour: it faces the detected crowd only when the prefetch is confident and
fresh, otherwise it turns to the station's captured yaw (point['yaw']). The
earlier "turn toward best_heading, retarget mid-turn" experiment was removed
(run 20261201_175550: it chased low-confidence guesses into walls; the
best_heading is always present so the safe point fallback became unreachable).
Over tourtest11 the only additions are per-station prefetch/final results
appended to logs/crowd_history.jsonl (with points/range_m/pose diagnostics)
and the crowd helper using /work/scripts/crowd_heading2.py (identical
detector, extra best_heading field). Everything else (relocalization, costmap
clear retry, corridor check, retries) is byte-identical to tourtest11.

The rest of this docstring is tourtest11's:
Full copy of tourtest10.py. Only behaviour change (new in tourtest11): when the
corridor check is called without an explicit heading, the reference axis is the
bearing from the robot to the goal instead of the robot's current heading (the
current yaw is still used when start and goal are closer than 0.5 m). After the
crowd-facing arrival turn the base can face 60-90 deg away from the next leg;
the old axis then rejected every plan for that leg as 'planned path leaves the
tour corridor (lateral)' even though the plan itself was straight (run
20261201_162648: p4->p5, goal 5.96 m lateral vs the 5.10 m limit, 33 retries
over 120 s). The lateral/length limits are unchanged; callers that pass an
explicit heading (mid-leg replans) keep the old behaviour. The accepted leg's
(max_lateral, limit) is now recorded in the status as `corridor`.

The rest of this docstring is tourtest10's:
Full copy of tourtest9.py (the deployed 07_turn runner) with two additions so a
transient blockage no longer parks the robot for the rest of the tour:
- leg-start retry (new in tourtest10): when the first precheck of a leg keeps
  failing (start/goal inflated, NavFn refuses every plan), re-plan every
  --retry-interval seconds for up to --retry-window seconds, clearing the
  costmaps and retrying the nearest-stand search each round, instead of
  aborting the whole tour on the first failure.
- mid-leg restart (new in tourtest10): after the existing 40/45 s abort timer,
  cancel the goal, clear the costmaps, relocalize and re-send the same goal,
  up to --leg-restarts times; only when that budget is exhausted raise
  'path blocked; operator needed'.
Everything else (crowd-facing arrival, pre-align, goal fallback, relocalization,
costmap clear retry, startup clear, holdpath behaviour tree) is byte-identical
to tourtest9, on the same bridge/guard/health/arrival contract. For reference,
the tourtest9 changes on top of tourtest8 were:
- faster turn (new in tourtest9): --turn-floor defaults to 0.8 rad/s (allowed
  0.2..1.0) and runs host_velocity_bridge_turn4.py, which promotes the worker's
  0.2 rad/s pure-rotation command to the floor. Following the audience or
  pre-aligning a leg no longer takes 5-6 s of stepping.
- earlier arrival (new in tourtest9): --arrive-radius defaults to 0.85 m and
  --arrive-hold to 0.3 s, so NavigateToPose is canceled mid-braking instead of
  crawling the last 0.2-0.3 m at the gait floor. The 07 stack raises the gait
  floor to 0.3 m/s so the remaining approach uses fewer, larger steps.
Everything else (crowd-facing arrival, pre-align, goal fallback, relocalization,
costmap clear retry) is byte-identical to tourtest8, on the same
bridge/guard/health/arrival contract:
- crowd-facing arrival (new in tourtest8): after cancel_xy the worker asks the
  child process scripts/crowd_heading.py for the map-frame bearing of the
  largest dynamic scan cluster (people). A confident answer earns one
  continuous presentation turn at the G1's own yaw ceiling, so the robot faces
  the visitors instead of pivoting in small steps toward the next leg. The
  `arrived` stage is reported before the turn, so narration can start while
  the robot turns. Low confidence falls back to the captured station yaw
  (--crowd-fallback point) or leaves the turn to pre-align (next). The turn is
  one-shot per station; pre-align is skipped only for stations that turned
  toward their audience. --crowd report logs the estimate without turning.
- station pre-align: while waiting at an arrived point (narration/next), the
  worker plans the upcoming leg and turns in place to its first path heading.
  A `next` then costs only the relocalize+precheck, not the long standstill
  turn. The stage stays `arrived` during the turn so the narration API is
  unaffected. Disable with --prealign off (tourtest2 behaviour).
- goal fallback: when a leg goal is inflated (99) in the costmaps, or NavFn
  rejects every cleared retry, the leg is retargeted to the nearest stand
  around the captured station that the planner accepts. Candidates are sampled
  in rings 0.2..1.5 m from the station (approach side first), validated with
  the same precheck (cells + NavFn + tour corridor). The substitute is recorded
  as substituted/offset_m in the status; if nothing is reachable the leg fails
  as before with the original error.
- station/stall relocalization: a bounded scan-to-map fit in the child process
  scripts/station_relocalization.py may reseed AMCL through /initialpose when
  the fit is decisively better. It runs before every leg (prior = previous
  route point) and once per leg after ~16 s without progress. report mode logs
  the fit without publishing; apply mode publishes only inside strict bounds.
- costmap clear retry: /global_costmap/clear_entirely_global_costmap and
  /local_costmap/clear_entirely_local_costmap are called when a precheck fails
  on an inflated start/goal or NavFn reports no path, and after ~8 s of no
  progress (debounced), before the existing forced replan/abort timers.
- cancel on position (new in tourtest4): once base_link is within the arrival
  radius of the station for a short hold, cancel NavigateToPose and stop. The G1 has no fine yaw,
  and the bridge promotes every tiny pure-rotation request to its --turn-floor
  (0.2 rad/s align -> 0.8 here), so the last-metre yaw check used to limit-cycle
  for ~20 s. The arrival dwell then does one continuous turn to the audience or
  the next leg heading.
- start-cell recovery (new in tourtest4): a big in-place turn physically moves
  the G1 (~0.8 m after 2.5 rad), which can leave base_link on an occupied or
  inflated cell; NavFn then refuses every path from that start (verified live:
  cost 100 start -> ABORTED, cost 96 start -> plan OK). If the precheck still
  fails on the start after one clear, the leg starts by rolling forward toward
  the nearest map/costmap-free cell (<=1.2 m, guard-protected) and hands the
  accepted Nav2 goal over while still moving. It never sits on a 99/100 start.

- mid-leg goal fallback (new in tourtest5): a station can turn lethal while the
  leg is already running (a visitor or pallet parks on it) and NavFn then
  aborts every replan for tens of seconds (run 174646: 817 refusals on p1).
  After 12 s without progress the active goal is canceled and the same
  nearest-stand search used at leg start runs from the live pose (start-cell
  checks relaxed because the robot may be sitting on an inflated cell). The
  leg retargets to the accepted stand instead of freezing; at most twice per
  leg.
- relaxed boundary relocalization (new in tourtest5): a scan fit that lands on
  the search edge is normally rejected (ambiguous_boundary). If the fit is
  otherwise decisive (inliers >= .8) and the correction stays inside the
  helper's own max-correction gate, one retry widens the search to +-1.0 m so
  a real drift near the edge is not thrown away.
- faster default forward cap (new in tourtest5): --max-forward defaults to .4,
  the stack ceiling (MPPI vx_max .4 / smoother max_velocity .4 / guard
  max_linear .4). Anything above .4 needs a new stack variant.
- relaxed arrival radius (new in tourtest7): the 0.18/0.30 m cancel rings made
  the last metre a fight with the turn-floor limit cycle (run 20261127_211018:
  ~2 min of stepping in place at the return point). Following the reference
  guide (goal_tolerance 0.60 m, yaw +-40 deg, align the heading once), the
  arrival check is now purely positional: within --arrive-radius (default
  0.60 m) for --arrive-hold (default 0.6 s) -> cancel_xy. The arrival dwell
  still does one continuous pre-align turn to the next leg heading, so the
  final yaw never has to be reached by MPPI. Route points are untouched; the
  station is still the goal, the runner just accepts a wider stand-off.

The worker never blocks on the matcher: it polls files while spinning and keeps
sending socket packets at >=20 Hz so the bridge interlock cannot latch.

Drives a captured route (logs/tour_route.json, map frame) leg by leg through
the guard stack: one long-lived hardware bridge for the whole tour, one
NavigateToPose per leg, arrival reported to the narration API through
logs/tour_status.json, and the next leg released with scripts/tour_ctl.py next.

Dynamic avoidance is the running wide stack (live /scan in both costmaps, 1 Hz
global replans, MPPI local avoidance, guard 0.65 m stop / 2.2 m slow). This
runner adds:
- a ComputePathToPose precheck plus start/goal costmap checks per leg;
- blocked detection from /guidebot/nav2/guard_status (>3 s reported as
  `blocked`; one forced replan after 20 s; operator error after 40 s);
- a stall detector (no 0.1 m progress in 25 s -> one forced replan);
- stable status/command files so the narration API can wait for `arrived`
  and release `next` without touching ROS.

Safety stays with the guard and bridge: every command already passed the
emergency/braking model, the guard owns the G1 gait floor, the operator enable
token covers the whole tour and is removed when the run ends. Expected FSM 801.

Status file (logs/tour_status.json):
  {run, stage: warming|ready_for_enable|navigating|arrived|finishing|done,
   point, index, total, distance_m, substituted, offset_m, prealign, blocked_s,
   stalled_s, replans, error, updated}
Control file (logs/tour_command.json, written by scripts/tour_ctl.py):
  {run, seq, command: next|stop, written}

Host (after `source ~/GuideBot/env.sh`; the bridge needs rclpy):
  python3 scripts/tourtest12.py --live --expected-fsm 801 --max-forward .8 \
      [--turn-floor .8] [--relocalize report|apply] \
      [--arrive-radius .85] [--arrive-hold .3] \
      [--crowd report|apply] [--crowd-fallback point|next|off] \
      [--crowd-recheck 2] \
      [--retry-window 120] [--retry-interval 3] [--leg-restarts 5]
  (finish at the last route point; --return-point explicitly appends an optional return)
Worker (container): --worker <sock> <enable> <status> <command> <preview>
                    <route> <cap> <start_index> <run_tag> <auto_continue>
                    <return_point> <relocalize> <goal_fallback> <prealign>
                    <arrive_radius> <arrive_hold> <crowd> <crowd_fallback>
                    <crowd_timeout> <retry_window> <retry_interval> <leg_restarts>
                    <crowd_recheck>
"""
import argparse
import json
import math
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time


def clear_leg_state(state):
    mission_fields = {'stage', 'preview', 'run', 'total', 'crowd_detector',
                      'tour_variant', 'reloc_mode', 'crowd_mode', 'startup_clear',
                      'updated', 'updated_monotonic', 'auto_continue'}
    for field in list(state):
        if field not in mission_fields:
            state.pop(field)


def worker(socket_path, enable_path, status_path, command_path, preview, route_path, cap,
           start_index, run_tag, auto_continue, return_path, reloc_mode,
           goal_fallback='nearest', prealign='off', arrive_radius=.85, arrive_hold=.3,
           crowd_mode='apply', crowd_fallback='audience', crowd_timeout=8.,
           retry_window=120., retry_interval=3., leg_restarts=5, crowd_recheck=2.):
    import rclpy
    from rclpy.action import ActionClient
    from rclpy.time import Time
    from geometry_msgs.msg import Twist, PoseWithCovarianceStamped
    from nav_msgs.msg import Odometry, OccupancyGrid
    from sensor_msgs.msg import LaserScan
    from nav2_msgs.action import NavigateToPose, ComputePathToPose
    from nav2_msgs.srv import ClearEntireCostmap
    from rclpy.qos import qos_profile_sensor_data, QoSProfile, DurabilityPolicy
    from std_msgs.msg import String
    from navigation_health_turn09 import NavigationHealth
    from motion_interlock import health_error
    nav2_arrival = os.getenv('GUIDEBOT_NAV2_ARRIVAL') == '1'
    from tour_motion05 import travel_velocity, should_refresh, TRAVEL_SPEED_MPS
    from speed_limit05 import SessionSpeedLimit
    from arrival_quality03 import cache_usable, confirmed_heading, stationary_history, wrap
    from drift_recovery0704 import RecoveryField as MatchField
    from arrival_turn0704 import (TURN_INPUT, TURN_OUTPUT, TURN_STATUS, TURN_NODE,
                                 guard_parameters, guarded_turn_values)
    from tour_policy070401 import choose_facing, read_prefetch, validate_audience_points
    route = json.loads(Path(route_path).read_text())['points']
    if not route:
        raise RuntimeError('route needs at least one point')
    if not 0 <= start_index < len(route):
        raise RuntimeError('start index outside the route')
    for point in route:
        values = [point.get(key) for key in ('x', 'y', 'yaw')]
        if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in values):
            raise RuntimeError('route point '+str(point.get('id'))+' is not finite')
    if return_path:
        recorded = json.loads(Path(return_path).read_text())
        values = [recorded.get(key) for key in ('x', 'y', 'yaw')]
        if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in values):
            raise RuntimeError('return point is not finite')
        route = route+[dict(id='return', x=values[0], y=values[1], yaw=values[2],
                           audience_yaw=recorded.get('audience_yaw'))]
    if crowd_mode == 'apply' and crowd_fallback == 'audience':
        validate_audience_points(route[start_index:])
    points = route[start_index:]
    total = len(route)
    rclpy.init()
    node = rclpy.create_node('guidebot_tour_nav')
    turn_test = os.getenv('GUIDEBOT_TURN_TEST_RUN') == run_tag
    health = NavigationHealth(node, independent=(not turn_test or os.getenv('GUIDEBOT_TURN_HEALTH_MODE')!='shared'))
    diagnostics = None
    if turn_test:
        from turn_diagnostics import TurnDiagnostics
        diagnostics=TurnDiagnostics(node,health,Path(status_path).with_name('turn-trace-'+run_tag+'.jsonl'))
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    sock.settimeout(.02)
    state = {'stage': 'warming', 'preview': preview, 'run': run_tag, 'total': total,
             'crowd_detector': '070401', 'tour_variant': '070401', 'auto_continue': bool(auto_continue)}
    geometry_match_budget = [leg_restarts]
    # The packet counter is a one-element list so that a same-named local
    # elsewhere in this function can never rebind it (a bare int was clobbered
    # by an arrival-time `seq = ...`, which latched reordered_sequence).
    tx_seq = [0]
    following, last_command, enabled_at = False, None, None
    final_translation_since = None
    final_deadline = None
    guard = {'stamp': 0., 'data': {}}
    odom, grids, grid_seq = {}, {}, {'global': 0}
    odom_history = []
    arrival_stability = [None]
    corridor_stats = {}
    stop_requested = False
    goal_handle = None
    last_cmd_seq = 0
    reloc_seq = [0]
    crowd_seq = [0]
    crowd_pending = [None]
    crowd_cached = [None]
    crowd_recheck = [None]
    crowd_started = [0.]
    crowd_transform = [None]
    arrival_scan = {}
    arrival_scan_history = []
    match_field = [None, None]
    departure_phase = [False]
    arrival_stopped = [None]
    helper = None
    speed_scope05 = None
    crowd_helper = None
    turn_guard_process = None
    turn_guard_log = None
    turn_control = dict(active=False, requested=0., command_stamp=0., fault=None,
                        first_output=None, arrival=False)
    turn_guard_status = dict(stamp=0., data={})

    def stop(_signal, _frame):
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    def send(values, *, localization_resume=False):
        if os.getenv('GUIDEBOT_PREPARE_FILE') and any(values) and not enabled_file_present():
            raise RuntimeError('Prepared leg cannot command motion before commit')
        packet = dict(seq=tx_seq[0], monotonic_ns=time.monotonic_ns(), velocity=list(values),
                      health=health.snapshot())
        if localization_resume:
            packet['localization_resume'] = True
        tx_seq[0] += 1
        if diagnostics is not None:diagnostics.record(packet['health'],state.get('stage'),odom.get('yaw'))
        try:
            sock.sendto(json.dumps(packet, allow_nan=False).encode(), socket_path)
        except OSError:
            # The host unlinks the bridge at shutdown; ignore sends already in flight.
            if not stop_requested:
                raise

    def velocity(message):
        nonlocal last_command, final_translation_since
        if following and not turn_control['active']:
            last_command = time.monotonic()
            command = travel_velocity(message.linear.x, message.linear.y, message.angular.z)
            if final_deadline is not None and nav2_arrival:
                # Let translation requests settle before moving. Pure turns
                # at the station belong to the guarded alignment channel.
                if command[0] <= 0.:
                    final_translation_since = None
                elif final_translation_since is None:
                    final_translation_since = last_command
                if final_translation_since is None or last_command-final_translation_since < .15:
                    command = (0., 0., 0.)
                try:
                    with Path(status_path).with_name('terminal_velocity_history.jsonl').open('a') as trace:
                        trace.write(json.dumps(dict(run=run_tag, monotonic=last_command, point=state.get('point'),
                                                    guard_request=guard['data'].get('request'),
                                                    guarded=[message.linear.x, message.angular.z],
                                                    bridge_request=command))+'\n')
                except OSError:
                    pass
            send(command)

    def turn_velocity(message):
        nonlocal last_command
        if not following or not turn_control['active']:
            return
        now = time.monotonic()
        turn_control['command_stamp'] = now
        last_command = now
        try:
            values = guarded_turn_values(message.linear.x, message.linear.y,
                                         message.angular.z, turn_control['requested'])
        except ValueError as exc:
            turn_control['fault'] = str(exc)
            values = (0., 0., 0.)
        send(values)
        if values[2] and turn_control['first_output'] is None:
            turn_control['first_output'] = now
            if (turn_control['arrival'] and arrival_stopped[0] is not None
                    and state.get('arrival_to_first_guarded_turn_s') is None):
                save(arrival_to_first_guarded_turn_s=round(now-arrival_stopped[0], 3))

    def turn_status(message):
        try:
            turn_guard_status.update(stamp=time.monotonic(), data=json.loads(message.data))
        except (ValueError, TypeError):
            turn_guard_status.update(stamp=0., data={})

    def guard_status(message):
        try:
            guard.update(stamp=time.monotonic(), data=json.loads(message.data))
        except (ValueError, TypeError):
            guard.update(stamp=0., data={})

    def warming_zero():
        if speed_scope05 is not None:
            speed_scope05.tick()
        if not following or (turn_control['active'] and
                             time.monotonic()-turn_control['command_stamp'] > .15):
            send((0., 0., 0.))

    def save(stage=None, **fields):
        if stage:
            state['stage'] = stage
        state.update(fields, updated_monotonic=time.monotonic(), updated=time.time())
        temporary = status_path+'.tmp'
        Path(temporary).write_text(json.dumps(state))
        os.replace(temporary, status_path)
        # Preserve each phase/result: the single status file is overwritten at P2.
        with Path(status_path).with_name('tour_status_01_history.jsonl').open('a') as history:
            history.write(json.dumps(state)+'\n')

    def spin_until(predicate, seconds, tick=None):
        deadline = time.monotonic()+seconds
        while not predicate() and time.monotonic()<deadline and not stop_requested:
            if tick is not None:
                tick()
            rclpy.spin_once(node, timeout_sec=.03)
        return predicate() and not stop_requested

    def odometry(message):
        p = message.pose.pose.position
        q = message.pose.pose.orientation
        odom.update(x=p.x, y=p.y,
                    yaw=math.atan2(2*(q.w*q.z+q.x*q.y), 1-2*(q.y*q.y+q.z*q.z)),
                    received=time.monotonic())
        odom_history.append((odom['received'], p.x, p.y, odom['yaw']))
        while odom_history and odom_history[0][0] < odom['received']-4.:
            odom_history.pop(0)
        checker = arrival_stability[0]
        stamp = message.header.stamp.sec*1000000000+message.header.stamp.nanosec
        if (checker is not None and message.header.frame_id == 'odom' and message.child_frame_id == 'base_link' and
                0 <= (node.get_clock().now().nanoseconds-stamp)/1e9 <= .5):
            checker.observe_odom(stamp, odom['received'], p.x, p.y, odom['yaw'])

    def arrival_pose(message):
        checker = arrival_stability[0]
        if checker is None or message.header.frame_id != 'map':
            return
        stamp = message.header.stamp.sec*1000000000+message.header.stamp.nanosec
        if not 0 <= (node.get_clock().now().nanoseconds-stamp)/1e9 <= .5:
            return
        p, q = message.pose.pose.position, message.pose.pose.orientation
        angle = math.atan2(2*(q.w*q.z+q.x*q.y), 1-2*(q.y*q.y+q.z*q.z))
        checker.observe_pose(stamp, time.monotonic(), p.x, p.y, angle)

    def angle_difference(first, second):
        return abs((first-second+math.pi) % (2*math.pi) - math.pi)

    def read_command():
        from full_tour_protocol import require_lease
        require_lease(Path(status_path).with_name('full_tour_lease.json'), run_tag)
        try:
            data = json.loads(Path(command_path).read_text())
        except (OSError, ValueError):
            return None
        if data.get('run') != run_tag:
            return None
        try:
            value = int(data['seq'])
        except (KeyError, TypeError, ValueError):
            return None
        if data.get('command') == 'next' and (state.get('stage') != 'arrived'
                or data.get('point') != state.get('point')
                or data.get('index') != state.get('index')):
            return None
        return data if value > last_cmd_seq else None

    def consume(data):
        nonlocal last_cmd_seq
        last_cmd_seq = int(data['seq'])

    def enabled_file_present():
        return Path(enable_path).exists()

    def global_grid(message):
        grids['global'] = message
        grid_seq['global'] += 1

    def geometry_scan(message):
        received = time.monotonic()
        arrival_scan.update(message=message, received=received)
        arrival_scan_history.append((received, message))
        del arrival_scan_history[:-6]

    latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    subscriptions = [node.create_subscription(Twist, '/guidebot/nav2/guard_cmd_vel', velocity, 1),
        node.create_subscription(Twist, TURN_OUTPUT, turn_velocity, 1),
        node.create_subscription(String, TURN_STATUS, turn_status, 1),
        node.create_subscription(LaserScan, '/scan',
            geometry_scan, qos_profile_sensor_data),
        node.create_subscription(String, '/guidebot/nav2/guard_status', guard_status, 1),
        node.create_subscription(Odometry, '/odom', odometry, qos_profile_sensor_data),
        node.create_subscription(PoseWithCovarianceStamped, '/amcl_pose', arrival_pose, 10),
        node.create_subscription(OccupancyGrid, '/map',
            lambda message: grids.update(map=message), latched),
        node.create_subscription(OccupancyGrid, '/global_costmap/costmap',
            global_grid, latched)]
    timer = node.create_timer(.05, warming_zero)
    navigator = ActionClient(node, NavigateToPose, '/navigate_to_pose')
    planner = ActionClient(node, ComputePathToPose, '/compute_path_to_pose')
    costmap_clear = {
        'global': node.create_client(ClearEntireCostmap,
            '/global_costmap/clear_entirely_global_costmap'),
        'local': node.create_client(ClearEntireCostmap,
            '/local_costmap/clear_entirely_local_costmap')}
    reloc_request = Path(status_path).with_name('reloc_request0704.json')
    reloc_result = Path(status_path).with_name('reloc_result0704.json')
    crowd_request = Path(status_path).with_name('crowd_request.json')
    crowd_result = Path(status_path).with_name('crowd_result.json')
    save()
    try:
        import yaml
        if node.get_publishers_info_by_topic(TURN_OUTPUT):
            raise RuntimeError('another arrival turn guard exists; refuse tour')
        parameters = yaml.safe_load(Path('/work/config/nav2_speed04_guard_055_squeeze_07_turn.yaml').read_text())
        turn_parameters = Path(status_path).with_name('arrival_turn_guard0704_params.yaml')
        turn_parameters.write_text(yaml.safe_dump(guard_parameters(parameters['velocity_guard']['ros__parameters'])))
        turn_guard_log = open(str(Path(status_path).with_name('arrival_turn_guard0704.log')), 'a')
        turn_guard_process = subprocess.Popen(
            [sys.executable, '/work/scripts/arrival_turn_guard0704.py', '--ros-args',
             '-r', '__node:='+TURN_NODE, '--params-file', str(turn_parameters)],
            stdout=turn_guard_log, stderr=subprocess.STDOUT)
        if reloc_mode != 'off':
            for stale in (reloc_request, reloc_result):
                if stale.exists():
                    stale.unlink()
            helper_log = open(str(Path(status_path).with_name('relocalization.log')), 'a')
            helper = subprocess.Popen(
                [sys.executable, '/work/scripts/station_relocalization_01.py',
                 '--request', str(reloc_request), '--result', str(reloc_result),
                 '--duration', '7200'],
                stdout=helper_log, stderr=subprocess.STDOUT)
            save(reloc_mode=reloc_mode)
        if crowd_mode != 'off':
            for stale in (crowd_request, crowd_result):
                if stale.exists():
                    stale.unlink()
            crowd_log = open(str(Path(status_path).with_name('crowd_heading.log')), 'a')
            crowd_helper = subprocess.Popen(
                [sys.executable, '/work/scripts/crowd_heading070401.py',
                 '--request', str(crowd_request), '--result', str(crowd_result),
                 '--duration', '7200'],
                stdout=crowd_log, stderr=subprocess.STDOUT)
            save(crowd_mode=crowd_mode)
        stable_since = [None]

        def ready():
            now = time.monotonic()
            good = (health_error(health.snapshot(), time.monotonic()) is None and odom and len(grids) == 2
                    and navigator.server_is_ready() and planner.server_is_ready()
                    and now-guard['stamp'] <= 1.5)
            if not good:
                stable_since[0] = None
                return False
            stable_since[0] = stable_since[0] if stable_since[0] is not None else now
            return now-stable_since[0] >= 2.

        def current_pose():
            tf = health.buffer.lookup_transform('map', 'base_link', Time())
            p, q = tf.transform.translation, tf.transform.rotation
            yaw = math.atan2(2*(q.w*q.z+q.x*q.y), 1-2*(q.y*q.y+q.z*q.z))
            return p.x, p.y, yaw, q

        def map_odom_pose():
            transform = health.buffer.lookup_transform('map', 'odom', Time())
            position, rotation = transform.transform.translation, transform.transform.rotation
            angle = math.atan2(2*(rotation.w*rotation.z+rotation.x*rotation.y),
                               1-2*(rotation.y**2+rotation.z**2))
            return position.x, position.y, angle

        def arrival_checkpoint():
            send((0., 0., 0.))
            if stop_requested or (not departure_phase[0] and not enabled_file_present()):
                raise RuntimeError('operator stopped or disarmed tour')
            queued = read_command()
            if queued and queued.get('command') == 'stop':
                consume(queued)
                raise RuntimeError('operator stopped tour')
            reason = health_error(health.snapshot(), time.monotonic())
            if reason:
                raise RuntimeError('arrival telemetry unhealthy: '+reason)

        def scan_map_quality():
            import numpy as np
            arrival_scan.pop('geometry_message', None)
            arrival_scan.pop('geometry_pose', None)
            message = arrival_scan.get('message')
            if message is None or time.monotonic()-arrival_scan['received'] > .5:
                return dict(ok=False, reason='scan_missing_or_stale')
            grid = grids.get('map')
            if grid is None or message.header.frame_id != 'base_link':
                return dict(ok=False, reason='map_or_scan_frame_invalid')
            if match_field[0] is not grid:
                match_field[:] = [grid, MatchField(grid)]
            transform = None
            for received, candidate in reversed(arrival_scan_history):
                age = (node.get_clock().now().nanoseconds
                       - candidate.header.stamp.sec*1000000000-candidate.header.stamp.nanosec)/1e9
                if candidate.header.frame_id != 'base_link' or time.monotonic()-received > .5 or not -.05 <= age <= .5:
                    continue
                try:
                    transform = health.buffer.lookup_transform(
                        'map', 'base_link', Time.from_msg(candidate.header.stamp))
                    message = candidate
                    break
                except Exception:
                    continue
            if transform is None:
                return dict(ok=False, reason='scan_time_tf_missing')
            arrival_scan['geometry_message'] = message
            position, rotation = transform.transform.translation, transform.transform.rotation
            angle = math.atan2(2*(rotation.w*rotation.z+rotation.x*rotation.y),
                               1-2*(rotation.y**2+rotation.z**2))
            arrival_scan['geometry_pose'] = (position.x, position.y, angle)
            ranges = np.asarray(message.ranges)
            angles = message.angle_min+np.arange(len(ranges))*message.angle_increment
            accepted = (np.isfinite(ranges) & (ranges >= max(.5, message.range_min))
                        & (ranges <= min(8., message.range_max)))
            points = np.column_stack((ranges[accepted]*np.cos(angles[accepted]),
                                      ranges[accepted]*np.sin(angles[accepted])))
            return match_field[1].evaluate(points, (position.x, position.y, angle))

        from arrival_latency_02 import stationary_window, verified_station
        deferred_costmap_refresh = [False]

        def wait_for_departure_stop(stage='checking_departure', arrival=False):
            save(stage, recovery='settling_before_geometry_check')
            deadline = time.monotonic()+10.
            while time.monotonic() < deadline:
                arrival_checkpoint()
                if (stationary_window(odom_history, time.monotonic()) if arrival
                        else stationary_history(odom_history, time.monotonic())):
                    return
                rclpy.spin_once(node, timeout_sec=.03)
            raise RuntimeError('robot did not settle for departure relocalization; operator needed')

        def sample_arrival_geometry(timeout=2.):
            # Three distinct scans after the stop request, with fresh odometry
            # stationary over at least 0.3 s. A normal arrival does not need
            # the full 3.2 s quiet window required before publishing initialpose.
            after_stamp = node.get_clock().now().nanoseconds
            deadline = time.monotonic()+timeout
            seen, results = set(), []
            while time.monotonic() < deadline:
                arrival_checkpoint()
                rclpy.spin_once(node, timeout_sec=.03)
                now = time.monotonic()
                history = [row for row in odom_history if row[0] >= now-.45]
                quiet = False
                if history and now-history[-1][0] <= .15 and history[-1][0]-history[0][0] >= .3:
                    _, x, y, yaw = history[-1]
                    quiet = all(math.hypot(px-x, py-y) < .02
                                and abs(math.atan2(math.sin(angle-yaw), math.cos(angle-yaw))) < .03
                                for _, px, py, angle in history)
                if not quiet:
                    seen.clear()
                    results.clear()
                    continue
                quality = scan_map_quality()
                message = arrival_scan.get('geometry_message')
                if message is None:
                    continue
                stamp = message.header.stamp.sec*10**9+message.header.stamp.nanosec
                if stamp <= after_stamp or stamp in seen:
                    continue
                seen.add(stamp)
                results.append(quality)
                if len(results) == 3:
                    return results
            return []

        def refresh_departure_costmaps():
            nonlocal following
            following = False
            arrival_checkpoint()
            if deferred_costmap_refresh[0]:
                save('checking_departure', recovery='refresh_costmaps_after_stationary_arrival')
                events = clear_costmaps()
                if set(events) != {'global:cleared', 'local:cleared'}:
                    raise RuntimeError('deferred arrival costmap clear failed')
                if not wait_costmap_update(tick=arrival_checkpoint):
                    raise RuntimeError('deferred arrival costmap update timeout')
                # Before actual travel retain the original perception refill.
                refill_until = time.monotonic()+3.
                if not spin_until(lambda: time.monotonic() >= refill_until, 4., arrival_checkpoint):
                    raise RuntimeError('deferred arrival perception refill timeout')
                deferred_costmap_refresh[0] = False
                save(deferred_costmap_refresh=False)

        def valid_cell(grid, x, y, label):
            ix = math.floor((x-grid.info.origin.position.x)/grid.info.resolution)
            iy = math.floor((y-grid.info.origin.position.y)/grid.info.resolution)
            if not (0 <= ix < grid.info.width and 0 <= iy < grid.info.height):
                raise RuntimeError(label+' outside map')
            value = grid.data[iy*grid.info.width+ix]
            if not 0 <= value < 99:
                raise RuntimeError(label+' occupied/unknown: '+str(value))

        def goal_pose(point):
            goal = NavigateToPose.Goal()
            goal.behavior_tree = "/work/config/navigation_guard_holdpath_timing.xml"
            goal.pose.header.frame_id = 'map'
            goal.pose.header.stamp = node.get_clock().now().to_msg()
            goal.pose.pose.position.x, goal.pose.pose.position.y = point['x'], point['y']
            goal.pose.pose.orientation.z = math.sin(point['yaw']/2)
            goal.pose.pose.orientation.w = math.cos(point['yaw']/2)
            return goal

        def precheck(goal, x, y, tick=None, strict_start=True, heading=None):
            for key, grid in grids.items():
                if strict_start:
                    valid_cell(grid, x, y, key+' start')
                valid_cell(grid, goal.pose.pose.position.x, goal.pose.pose.position.y,
                           key+' '+str(goal.pose.pose.position.x))
            request = ComputePathToPose.Goal()
            request.goal, request.planner_id = goal.pose, 'GridBased'
            future = planner.send_goal_async(request)
            if not spin_until(future.done, 3, tick):
                raise RuntimeError('planner acceptance timeout')
            planned = future.result()
            if not planned.accepted:
                raise RuntimeError('planner rejected')
            future = planned.get_result_async()
            if not spin_until(future.done, 3, tick) or future.result().status != 4:
                raise RuntimeError('no valid path')
            path = future.result().result.path.poses
            coordinates = [(pose.pose.position.x, pose.pose.position.y) for pose in path]
            length = sum(math.hypot(b[0]-a[0], b[1]-a[1]) for a, b in zip(coordinates, coordinates[1:]))
            straight = math.hypot(goal.pose.pose.position.x-x, goal.pose.pose.position.y-y)
            if heading is not None:
                reference_yaw = heading
            elif straight >= .5:
                # Align the corridor with the leg itself. After the crowd turn
                # the base can face 60-90 deg away from the goal, and the old
                # heading axis rejected straight plans as lateral excursions.
                reference_yaw = math.atan2(goal.pose.pose.position.y-y,
                                           goal.pose.pose.position.x-x)
            else:
                reference_yaw = yaw
            lateral = max(abs(-math.sin(reference_yaw)*(a-x)+math.cos(reference_yaw)*(b-y))
                          for a, b in coordinates)
            corner = max(2., .5*straight+2.)
            corridor_stats['lateral'], corridor_stats['limit'] = lateral, corner
            if lateral > corner:
                raise RuntimeError('planned path leaves the tour corridor (lateral)')
            if length > 1.75*straight+3.:
                raise RuntimeError('planned path leaves the tour corridor (length)')
            if len(path) < 2:
                raise RuntimeError('planned path is degenerate')
            # The captured yaw is the old plan's end heading, not a real facing
            # requirement. Use today's final approach direction so the goal can
            # be reached without an artificial in-place turn.
            reference = coordinates[0]
            for candidate in reversed(coordinates[:-1]):
                if math.hypot(candidate[0]-coordinates[-1][0],
                              candidate[1]-coordinates[-1][1]) >= .2:
                    reference = candidate
                    break
            dx, dy = coordinates[-1][0]-reference[0], coordinates[-1][1]-reference[1]
            approach = math.atan2(dy, dx) if math.hypot(dx, dy) >= .05 else reference_yaw
            first = coordinates[0]
            for candidate in coordinates[1:]:
                if math.hypot(candidate[0]-coordinates[0][0],
                              candidate[1]-coordinates[0][1]) >= .2:
                    first = candidate
                    break
            dx, dy = first[0]-coordinates[0][0], first[1]-coordinates[0][1]
            initial = math.atan2(dy, dx) if math.hypot(dx, dy) >= .05 else reference_yaw
            corridor_stats['path'] = coordinates
            return length, len(path), approach, initial

        def clear_costmaps():
            events = []
            for name, client in costmap_clear.items():
                if not client.service_is_ready():
                    events.append(name+':unavailable')
                    continue
                future = client.call_async(ClearEntireCostmap.Request())
                if spin_until(future.done, 2.) and not future.exception():
                    events.append(name+':cleared')
                else:
                    events.append(name+':failed')
            return events

        def wait_costmap_update(timeout=2.5, tick=None):
            # The global costmap republishes at 1 Hz; a fresh master message
            # proves the static/inflation layers were rebuilt after a clear.
            target = grid_seq['global']+1
            return spin_until(lambda: grid_seq['global'] >= target, timeout, tick)

        def precheck_with_clear(goal, x, y, tick=None):
            try:
                return precheck(goal, x, y, tick), None
            except RuntimeError as exc:
                text = str(exc)
                if not any(key in text for key in ('occupied/unknown', 'no valid path',
                                                   'planner rejected')):
                    raise
                events = clear_costmaps()
                wait_costmap_update(tick=tick)
                return precheck(goal, x, y, tick), events

        def wait_for_leg(point, x, y):
            """Keep re-planning a blocked leg start until the path opens.

            The first precheck of a leg can fail because a visitor or pallet is
            parked on the station or the start cell. Instead of aborting the
            whole tour (tourtest9 behaviour), retry every retry_interval seconds
            for up to retry_window seconds: clear the costmaps, spin (the
            warming-zero timer keeps the socket fed so the bridge never
            latches), re-precheck, and if the goal is still refused run the
            nearest-stand search. Returns the accepted stand tuple, or None
            when the window expires or the operator stops.
            """
            deadline = time.monotonic()+retry_window
            attempts = 0
            while not stop_requested and time.monotonic() < deadline:
                if attempts:
                    spin_until(lambda: False, retry_interval)
                    if stop_requested:
                        break
                    clear_costmaps()
                    wait_costmap_update()
                attempts += 1
                save(point=point['id'], index=index+1, total=total,
                     recovery='retry', retry_n=attempts,
                     retry_s=round(max(0., deadline-time.monotonic()), 1))
                try:
                    px, py, _, _ = current_pose()
                except Exception:
                    px, py = x, y
                try:
                    checked = precheck_with_clear(goal_pose(point), px, py)[0]
                    return point, checked, 0
                except RuntimeError as exc:
                    if ' start ' in str(exc):
                        raise
                remaining = deadline-time.monotonic()
                if goal_fallback == 'nearest' and remaining > 2.:
                    stand = find_substitute_goal(
                        point, px, py, budget=max(2., min(10., remaining)))
                    if stand is not None:
                        save(point=point['id'], index=index+1, total=total,
                             recovery='retry_substitute', retry_n=attempts)
                        return stand
            return None

        def find_substitute_goal(point, x, y, budget=25., tick=None,
                                 strict_start=True, heading=None):
            """Nearest reachable stand around a station the planner refuses.

            Rings of 0.2..1.5 m around the captured goal, approach side first
            (the robot came from there), each validated by the full precheck:
            both costmap cells plus a NavFn plan inside the tour corridor.
            Inflated/lethal cells reject instantly; only free stands cost a
            planner call, capped so a dead end cannot stall the leg.
            Returns (candidate_point, precheck_tuple, tries) or None.
            """
            started = time.monotonic()
            approach = math.atan2(point['y']-y, point['x']-x)
            offsets = sorted((k*math.pi/12 for k in range(24)),
                             key=lambda a: abs(math.atan2(math.sin(a-approach),
                                                          math.cos(a-approach))))
            tries = 0
            for radius in [0.2+0.1*k for k in range(14)]:
                for angle in offsets:
                    candidate = dict(id=point['id'], yaw=point['yaw'],
                                     x=round(point['x']+radius*math.cos(angle), 4),
                                     y=round(point['y']+radius*math.sin(angle), 4))
                    try:
                        info = precheck(goal_pose(candidate), x, y, tick,
                                        strict_start, heading)
                    except RuntimeError as exc:
                        text = str(exc)
                        if strict_start and ' start ' in text:
                            return None
                        if 'occupied/unknown' in text or 'outside map' in text:
                            continue
                        tries += 1
                        if tries >= 6 or time.monotonic()-started > budget:
                            return None
                        continue
                    return candidate, info, tries
            return None

        def relocalize(reason, prior=None, timeout=20., max_shift=None):
            nonlocal last_command
            if helper is None:
                return dict(applied=False, verified=False, reason='off')
            # A cold one-target leg has no route corridor yet. The wide
            # matcher requires at least two path points; use the existing
            # bounded stationary matcher until planning supplies a corridor.
            if reason == 'drift06' and len(corridor_stats.get('path', [])) < 2:
                reason = 'stationary_departure'

            def run(shift):
                nonlocal last_command
                reloc_seq[0] += 1
                request = dict(seq=reloc_seq[0], mode='report' if preview else reloc_mode, reason=reason,
                               prior=list(prior) if prior is not None else None,
                               timeout=float(timeout))
                if shift is not None:
                    request['max_shift'] = float(shift)
                if reason == 'drift06':
                    request['path'] = corridor_stats.get('path', [])
                temporary = str(reloc_request)+'.tmp'
                Path(temporary).write_text(json.dumps(request))
                os.replace(temporary, reloc_request)
                deadline = time.monotonic()+timeout+5.
                last_send = 0.
                result = {}
                while time.monotonic() < deadline and not stop_requested:
                    rclpy.spin_once(node, timeout_sec=.02)
                    now = time.monotonic()
                    if following and now-last_send >= .05:
                        # The matcher runs in another process; keep feeding the
                        # bridge so its 0.25 s command timeout cannot latch.
                        send((0., 0., 0.))
                        last_command = now
                        last_send = now
                    try:
                        data = json.loads(reloc_result.read_text())
                    except (OSError, ValueError):
                        data = None
                    if isinstance(data, dict) and data.get('seq') == reloc_seq[0]:
                        result = data
                        break
                if not result:
                    result = dict(applied=False, verified=False, reason='timeout')
                return result

            result = run(max_shift)
            # A fit parked on the search edge (ambiguous_boundary) is usually a
            # real drift just outside the default window when the inliers are
            # near-perfect. Retry once with a wider window; the helper's own
            # max-correction gate still bounds whatever it publishes.
            if (result.get('reason') == 'ambiguous_boundary' and max_shift is None
                    and float(result.get('inliers') or 0.) >= .8):
                wider = run(1.0)
                if wider.get('applied') or wider.get('reason') != 'ambiguous_boundary':
                    result = wider
            if result.get('applied') and not result.get('verified') and reason != 'drift06':
                save(relocalization_failure=dict(result, request_reason=reason))
                raise RuntimeError('station relocalization unconfirmed; operator needed')
            return result

        def wait_for_verified_geometry(force_match=False):
            """Bounded automatic retries, then zero-speed wait for operator localization."""
            deadline = time.monotonic()+retry_window
            attempts = 0
            while True:
                arrival_checkpoint()
                qualities = sample_arrival_geometry()
                needs_initial_search = force_match and attempts == 0 and geometry_match_budget[0] > 0
                if qualities and all(item.get('ok') for item in qualities) and not needs_initial_search:
                    save(geometry_quality=qualities[-1], arrival_geometry_samples=qualities,
                         localization_wait=False)
                    return dict(applied=False, verified=True, reason='stationary_multiscan_confirmed')
                if (attempts < leg_restarts and geometry_match_budget[0] > 0
                        and time.monotonic() < deadline and helper is not None):
                    attempts += 1
                    geometry_match_budget[0] -= 1
                    fix = relocalize('drift06', None, 30.)
                    save('recovering', recovery='geometry_recovery_result', geometry_fix=fix,
                         geometry_retry_n=attempts)
                    if fix.get('applied') and fix.get('verified'):
                        return fix
                else:
                    save('localization_wait', recovery='awaiting_valid_stationary_localization',
                         localization_wait=True, geometry_retry_n=attempts)
                # Never consume Next as permission to move with invalid geometry.
                # Stop, disarm and unhealthy telemetry retain their original interlocks.
                spin_until(lambda: False, retry_interval, arrival_checkpoint)

        def recover_localization(goal, result_future):
            nonlocal following
            following = False
            started = time.monotonic()
            stable_since[0] = None

            def hold():
                send((0., 0., 0.))
                if stop_requested or not enabled_file_present():
                    raise RuntimeError('operator stopped or disarmed tour')
                command = read_command()
                if command and command.get('command') == 'stop':
                    consume(command)
                    raise RuntimeError('operator stopped tour')

            hold()
            save('recovering', recovery='localization_unconfirmed')
            if not result_future.done():
                cancellation = goal_handle.cancel_goal_async()
                if not spin_until(cancellation.done, 2., hold) or not spin_until(result_future.done, 3., hold):
                    raise RuntimeError('localization recovery could not stop old navigation goal')

            def recovered():
                return ready() and stationary_window(odom_history, time.monotonic())

            if not spin_until(recovered, max(0., 5.-(time.monotonic()-started)), hold):
                hold()
                save('localization_wait', recovery='localization_recovery_retry')
                while not spin_until(recovered, 5., hold):
                    hold()

            def resume_checkpoint():
                arrival_checkpoint()
                send((0., 0., 0.), localization_resume=True)

            resume_checkpoint()
            # Give the bridge time to observe a fresh zero before submitting a new goal.
            resume_at = time.monotonic()+.15
            if not spin_until(lambda: time.monotonic() >= resume_at, .5, resume_checkpoint):
                raise RuntimeError('localization recovery interrupted before replanning')
            goal.pose.header.stamp = node.get_clock().now().to_msg()
            return send_goal(goal, tick=resume_checkpoint)

        def recover_aborted_goal(goal, restart):
            nonlocal following
            following = False
            crowd_pending[0] = None
            stable_since[0] = None
            deadline = time.monotonic()+retry_window

            def checkpoint():
                send((0., 0., 0.))
                if stop_requested:
                    raise RuntimeError('operator stopped tour')
                if not enabled_file_present():
                    raise RuntimeError('operator disarmed the tour')
                command = read_command()
                if command and command.get('command') == 'stop':
                    consume(command)
                    raise RuntimeError('operator stopped tour')
                reason = health_error(health.snapshot(), time.monotonic())
                if reason:
                    raise RuntimeError('recovery telemetry unhealthy: '+reason)

            checkpoint()
            save('recovering', recovery='nav2_aborted', nav2_status=6,
                 restarts=restart, retry_n=0, error=None)
            events = clear_costmaps()
            if not wait_costmap_update(tick=checkpoint):
                raise RuntimeError('recovery costmap update timeout')
            checkpoint()
            fix = relocalize('stall', None, 15.)
            checkpoint()
            if fix.get('applied'):
                events = clear_costmaps()
                if not wait_costmap_update(tick=checkpoint):
                    raise RuntimeError('recovery costmap update timeout')
            refill_until = time.monotonic()+3.
            if not spin_until(lambda: time.monotonic() >= refill_until,
                              4., checkpoint):
                checkpoint()
                raise RuntimeError('recovery perception refill timeout')
            attempts = 0
            problem = 'waiting for stable telemetry'
            while True:
                checkpoint()
                if ready():
                    attempts += 1
                    try:
                        px, py, _, _ = current_pose()
                        checked = precheck(goal, px, py, tick=checkpoint)
                    except RuntimeError as exc:
                        checkpoint()
                        problem = str(exc)
                    else:
                        checkpoint()
                        save('recovering', recovery='nav2_path_ready',
                             clear_events=events, retry_n=attempts,
                             restarts=restart, reloc=dict(
                                 reason=fix.get('reason'),
                                 applied=bool(fix.get('applied')),
                                 verified=bool(fix.get('verified'))))
                        return checked
                remaining = deadline-time.monotonic()
                if remaining <= 0.:
                    raise RuntimeError('Nav2 recovery exhausted: '+problem)
                save('recovering', recovery='nav2_wait_path', restarts=restart,
                     retry_n=attempts, retry_s=round(remaining, 1),
                     retry_reason=problem)
                spin_until(lambda: False, min(retry_interval, remaining), checkpoint)

        def recover_geometry(goal, target, attempt, force_match=False):
            nonlocal following
            recovery_started = time.monotonic()
            following = False
            send((0., 0., 0.))
            crowd_pending[0] = None
            crowd_transform[0] = None
            save('recovering', recovery='geometry_drift_hold', geometry_restarts=attempt)
            snapshot_folder = Path(status_path).parent/'diagnostics'
            snapshot_folder.mkdir(parents=True, exist_ok=True)
            message = arrival_scan.get('geometry_message', arrival_scan.get('message'))
            grid = grids.get('map')
            if message is not None and grid is not None:
                snapshot = dict(run=run_tag, point=point['id'], reason='geometry_drift_hold',
                    quality=state.get('geometry_quality'), pose=arrival_scan.get('geometry_pose'),
                    scan_stamp=[message.header.stamp.sec, message.header.stamp.nanosec],
                    ranges=[float(value) if math.isfinite(value) else None for value in message.ranges],
                    angle_min=message.angle_min, angle_increment=message.angle_increment,
                    path=corridor_stats.get('path', []), map_data=list(grid.data),
                    map_width=grid.info.width, map_height=grid.info.height,
                    map_resolution=grid.info.resolution,
                    map_origin=[grid.info.origin.position.x, grid.info.origin.position.y],
                    map_quaternion=[grid.info.origin.orientation.x, grid.info.origin.orientation.y,
                                    grid.info.origin.orientation.z, grid.info.origin.orientation.w])
                snapshot_file = snapshot_folder/('drift0702_'+run_tag+'_'+str(index+1)+'_'+str(attempt)+'.json')
                snapshot_file.write_text(json.dumps(snapshot, allow_nan=False))
                save(geometry_snapshot=str(snapshot_file))
            if goal_handle is not None:
                cancellation = goal_handle.cancel_goal_async()
                if not spin_until(cancellation.done, 2., arrival_checkpoint):
                    raise RuntimeError('geometry recovery could not confirm goal cancellation')
            wait_for_departure_stop(stage='recovering', arrival=True)
            arrival_checkpoint()
            qualities = sample_arrival_geometry()
            save(arrival_geometry_samples=qualities)
            if force_match or not qualities or not all(item.get('ok') for item in qualities):
                fix = wait_for_verified_geometry(force_match=force_match)
                save('recovering', recovery='geometry_recovery_result', geometry_fix=fix)
                if not fix.get('verified'):
                    raise RuntimeError('geometry recovery not verified: '+str(fix.get('reason')))
            else:
                save('recovering', recovery='geometry_stabilized_without_reseed', geometry_quality=qualities[-1])
            arrival_checkpoint()
            # Speech needs a verified, stopped station; rebuilding travel
            # costmaps is needed only before the next actual departure. Never
            # use this shortcut for a station outside the original radius.
            pose_x, pose_y = current_pose()[:2]
            distance = math.hypot(pose_x-target['x'], pose_y-target['y'])
            final_samples = sample_arrival_geometry()
            if verified_station(final_samples, distance, arrive_radius):
                deferred_costmap_refresh[0] = True
                save('navigating', recovery='geometry_confirmed_stationary_presentation',
                     distance_m=distance, geometry_quality=final_samples[-1],
                     arrival_geometry_samples=final_samples, deferred_costmap_refresh=True,
                     arrival_recovery_s=round(time.monotonic()-recovery_started, 3))
                return None
            events = clear_costmaps()
            if set(events) != {'global:cleared', 'local:cleared'}:
                raise RuntimeError('geometry recovery costmap clear failed')
            if not wait_costmap_update(tick=arrival_checkpoint):
                raise RuntimeError('geometry recovery costmap rebuild timeout')
            refill_started = time.monotonic()
            stable_since[0] = None
            observed = set()

            def safe_to_resume():
                quality = scan_map_quality()
                message = arrival_scan.get('geometry_message')
                if message is not None and quality.get('ok'):
                    observed.add((message.header.stamp.sec, message.header.stamp.nanosec))
                else:
                    observed.clear()
                state['geometry_quality'] = quality
                return ready() and len(observed) >= 3 and time.monotonic()-refill_started >= 3.

            if not spin_until(safe_to_resume, 10., arrival_checkpoint):
                raise RuntimeError('geometry recovery did not remain healthy after refill')
            pose_x, pose_y = current_pose()[:2]
            distance = math.hypot(pose_x-target['x'], pose_y-target['y'])
            if distance <= arrive_radius:
                save('navigating', recovery='geometry_confirmed_arrival', distance_m=distance,
                     arrival_recovery_s=round(time.monotonic()-recovery_started, 3))
                return None
            length, path_points, approach, initial = precheck(goal, pose_x, pose_y, tick=arrival_checkpoint)
            arrival_checkpoint()
            goal.pose.header.stamp = node.get_clock().now().to_msg()
            if not nav2_arrival:
                goal.pose.pose.orientation.z = math.sin(approach/2)
                goal.pose.pose.orientation.w = math.cos(approach/2)
            save('navigating', recovery='geometry_recovery_resume',
                 geometry_restarts=attempt, path_length_m=round(length, 2), path_points=path_points,
                 arrival_recovery_s=round(time.monotonic()-recovery_started, 3))
            return send_goal(goal, tick=arrival_checkpoint)

        def finish_station_after_turn(goal, target, facing, facing_source, *, settle_timeout=30., measure_only=False):
            """Accept a stopped, stable estimate without scan-match recovery."""
            nonlocal following
            from arrival_stability import ArrivalStability
            from localization_confirmation import ConfirmationLease
            following = False
            send((0., 0., 0.))
            if facing is not None and state.get('arrival_turn_status') not in ('completed', 'already_facing'):
                raise RuntimeError('arrival turn incomplete; cannot accept a stable station')
            started = time.monotonic()
            after_ns = node.get_clock().now().nanoseconds
            checker = ArrivalStability(after_ns)
            arrival_stability[0] = checker
            save('checking_arrival', arrival_confirmation_policy='parallel_stop_and_pose',
                 arrival_position_verified=False, arrival_geometry_required=False,
                 arrival_estimate_stable=False)
            try:
                # The lease keeps scan-paced AMCL feedback enabled. Its older
                # serial stop/pose decision is deliberately not used here.
                with ConfirmationLease('arrival', after_ns=after_ns):
                    deadline = started+settle_timeout
                    while time.monotonic() < deadline:
                        arrival_checkpoint()
                        rclpy.spin_once(node, timeout_sec=.02)
                        now = time.monotonic()
                        evidence = checker.status(now)
                        if not evidence['stable']:
                            continue
                        arrival_checkpoint()
                        x, y, yaw, _ = current_pose()
                        distance = math.hypot(x-target['x'], y-target['y'])
                        if measure_only:
                            return x, y, yaw
                        if not math.isfinite(distance) or not math.isfinite(yaw):
                            raise RuntimeError('stable arrival estimate is not finite')
                        yaw_error = None if facing is None else wrap(facing-yaw)
                        position_verified = distance <= arrive_radius
                        if not position_verified or (yaw_error is not None and abs(yaw_error) > .2):
                            node.get_logger().warning(
                                f"到点复验超差，继续任务。"
                                f"位置误差 {distance:.3f} m（容差 {arrive_radius:.3f} m），"
                                f"朝向误差 {yaw_error if yaw_error is not None else '未设置'} rad（容差 0.20 rad）")
                        deferred_costmap_refresh[0] = True
                        save(arrival_estimate_stable=True, arrival_position_verified=position_verified,
                             arrival_pose=dict(x=x, y=y, yaw=yaw), arrival_yaw_error_rad=yaw_error,
                             arrival_position_corrected=False, distance_m=distance,
                             arrival_stability=evidence,
                             arrival_confirmation_s=round(now-started, 3),
                             deferred_costmap_refresh=True)
                        return distance, facing, False
                    raise RuntimeError(f'arrival odometry/AMCL did not stabilize within {settle_timeout:g} seconds')
            finally:
                arrival_stability[0] = None
                send((0., 0., 0.))

        def crowd_begin(timeout, window=1.2):
            if crowd_helper is None:
                return None
            crowd_seq[0] += 1
            request = dict(seq=crowd_seq[0],
                           timeout=min(window, max(.6, timeout-2.)))
            temporary = str(crowd_request)+'.tmp'
            Path(temporary).write_text(json.dumps(request))
            os.replace(temporary, crowd_request)
            crowd_started[0] = time.monotonic()
            try:
                crowd_transform[0] = map_odom_pose()
            except Exception:
                crowd_transform[0] = None
            return crowd_seq[0]

        def crowd_await(seq, seconds):
            deadline = time.monotonic()+seconds
            result = {}
            while time.monotonic() < deadline and not stop_requested:
                rclpy.spin_once(node, timeout_sec=.02)
                # Not following after arrival, so the 20 Hz timer already keeps
                # the bridge fed with zeros while the helper gathers frames.
                try:
                    data = json.loads(crowd_result.read_text())
                except (OSError, ValueError):
                    data = None
                if isinstance(data, dict) and data.get('seq') == seq:
                    result = data
                    break
            return result or dict(ok=False, reason='timeout')

        def crowd_heading(timeout, window=3.):
            seq = crowd_begin(timeout, window)
            if seq is None:
                return dict(ok=False, reason='off')
            return crowd_await(seq, timeout)

        def send_goal(goal, tick=None):
            nonlocal goal_handle, following, enabled_at, last_command
            if os.getenv('GUIDEBOT_PREPARE_FILE') and not enabled_file_present():
                raise RuntimeError('Prepared departure cannot send navigation goals before commit')
            future = navigator.send_goal_async(goal)
            if not spin_until(future.done, 3, tick):
                raise RuntimeError('navigation acceptance timeout')
            handle = future.result()
            if not handle.accepted:
                raise RuntimeError('navigation rejected')
            goal_handle = handle
            following = True
            last_command = None
            enabled_at = time.monotonic()
            return handle.get_result_async()

        align_pub = node.create_publisher(Twist, '/guidebot/nav2/raw_cmd_vel', 1)
        turn_pub = node.create_publisher(Twist, TURN_INPUT, 1)

        def align(target, seconds, stop_on_next=False, local_reference=False, *, stop_angle=.12):
            # G1 in-place turns crawl; a steady pure-rotation command through
            # smoother+guard beats MPPI's intermittent rotate-then-drive. The
            # bridge promotes the pure 0.2 request to --turn-floor (0.8 here),
            # so this turns at the configured ceiling in one continuous pass.
            nonlocal following, last_command
            # Pin the arrival bearing in local odometry for this whole turn.
            # Normal AMCL map->odom corrections do not cancel local rotation.
            local_target = odom.get('yaw', 0.)+wrap(target-current_pose()[2])
            turn_control.update(active=True, requested=0., command_stamp=time.monotonic(),
                                fault=None, first_output=None, arrival=local_reference)
            following = True
            last_command = time.monotonic()
            started = time.monotonic()
            from full_tour_protocol import TurnProgress
            progress = TurnProgress()
            last_turn_status = started
            blocked_since = None
            command = Twist()
            remaining = 0.
            pressed = False
            # Flush the navigation smoother, but never accept its residual
            # output while turn_control owns the bridge.
            align_pub.publish(Twist())
            try:
                while not stop_requested:
                    rclpy.spin_once(node, timeout_sec=.02)
                    now = time.monotonic()
                    reason = health_error(health.snapshot(), time.monotonic())
                    if reason:
                        raise RuntimeError('navigation telemetry became unhealthy: '+reason)
                    if not enabled_file_present():
                        raise RuntimeError('operator disarmed the tour')
                    if turn_control['fault'] or turn_guard_process.poll() is not None:
                        raise RuntimeError('arrival turn guard failed: '+str(turn_control['fault']))
                    if now-turn_control['command_stamp'] > .5:
                        raise RuntimeError('arrival turn guard output stale')
                    queued = read_command()
                    if queued:
                        if queued.get('command') == 'stop':
                            consume(queued)
                            raise RuntimeError('operator stopped tour')
                        if queued.get('command') == 'next':
                            consume(queued)
                            if stop_on_next:
                                pressed = True
                                break
                    data = turn_guard_status['data']
                    blocked = bool(data.get('blocked')) and data.get('reason') in (
                        'blocked_obstacle', 'obstacle_inside_footprint')
                    if blocked:
                        blocked_since = blocked_since if blocked_since is not None else now
                        if now-blocked_since > 6.:
                            raise RuntimeError('alignment blocked; operator needed')
                    else:
                        blocked_since = None
                    if local_reference and crowd_recheck[0] is not None:
                        refined = read_prefetch(crowd_result, crowd_recheck[0], time.time(),
                            None, None, (odom['x'], odom['y'], odom['yaw']), current_pose()[2])
                        if refined.get('ok'):
                            local_target = refined['local_heading']
                            crowd_recheck[0] = None
                            save(crowd_source='crowd_recheck', crowd_recheck_result=refined)
                    yaw_now = odom.get('yaw', 0.) if local_reference else current_pose()[2]
                    selected_target = local_target if local_reference else target
                    remaining = wrap(selected_target-yaw_now)
                    if abs(remaining) <= stop_angle:
                        break
                    if now-started > seconds:
                        raise RuntimeError('alignment timed out before reaching its heading')
                    progress.check(now, odom['x'], odom['y'], odom.get('yaw', 0.),
                                   turn_control['first_output'] is not None and not blocked)
                    if now-last_turn_status >= 1.:
                        save(yaw_error=round(remaining,3), turn_elapsed_s=round(now-started,2),
                             turn_odom_yaw=round(odom.get('yaw',0.),3))
                        last_turn_status = now
                    command.angular.z = math.copysign(.2, remaining)
                    turn_control['requested'] = command.angular.z
                    turn_pub.publish(command)
            finally:
                command.angular.z = 0.
                turn_pub.publish(command)
                align_pub.publish(Twist())
                turn_control.update(active=False, requested=0.)
                following = False
                send((0., 0., 0.))
            return remaining, pressed

        def present(target_yaw):
            """One continuous turn to face the visitors; never a step-and-check dance."""
            nonlocal following, last_command
            error = math.atan2(math.sin(target_yaw-current_pose()[2]),
                               math.cos(target_yaw-current_pose()[2]))
            if abs(error) <= .2:
                return error, False
            following = True
            last_command = time.monotonic()
            try:
                left, pressed = align(target_yaw, 30., stop_on_next=True, local_reference=True)
            finally:
                following = False
                send((0., 0., 0.))
                last_command = time.monotonic()
            return left, pressed

        def present_with_recheck(provisional, seq, deadline):
            """Turn toward the best guess now; follow a confident recheck mid-turn.

            The prefetch window runs while the robot is still moving, so a
            low-confidence answer is common. Instead of waiting a second window
            after the stop, start the presentation turn immediately toward the
            provisional bearing and let request `seq` (a fresh stationary
            window, already running) retarget the remaining angle when it lands
            confident. Only after the robot is already facing the guess does it
            wait for the request to resolve, so arriving never adds dead time
            before the turn. A guessed bearing that the recheck rejects is kept.
            """
            nonlocal following, last_command
            following = True
            last_command = time.monotonic()
            target = float(provisional)
            result = None
            started = time.monotonic()
            blocked_since = None
            pressed = False
            command = Twist()
            try:
                while not stop_requested:
                    rclpy.spin_once(node, timeout_sec=.02)
                    now = time.monotonic()
                    reason = health_error(health.snapshot(), time.monotonic())
                    if reason:
                        raise RuntimeError('navigation telemetry became unhealthy: '+reason)
                    if not enabled_file_present():
                        raise RuntimeError('operator disarmed the tour')
                    queued = read_command()
                    if queued:
                        if queued.get('command') == 'stop':
                            consume(queued)
                            raise RuntimeError('operator stopped tour')
                        if queued.get('command') == 'next':
                            consume(queued)
                            pressed = True
                            break
                    if result is None:
                        data = None
                        try:
                            data = json.loads(crowd_result.read_text())
                        except (OSError, ValueError):
                            pass
                        if isinstance(data, dict) and data.get('seq') == seq:
                            result = data
                            if (data.get('ok')
                                    and isinstance(data.get('heading'), (int, float))):
                                target = float(data['heading'])
                        elif now >= deadline:
                            result = dict(ok=False, reason='timeout')
                    data_guard = guard['data']
                    blocked = bool(data_guard.get('blocked')) and data_guard.get('reason') in (
                        'blocked_obstacle', 'obstacle_inside_footprint')
                    if blocked:
                        blocked_since = blocked_since if blocked_since is not None else now
                        if now-blocked_since > 6.:
                            raise RuntimeError('alignment blocked; operator needed')
                    else:
                        blocked_since = None
                    remaining = math.atan2(math.sin(target-current_pose()[2]),
                                           math.cos(target-current_pose()[2]))
                    if abs(remaining) <= .12:
                        # Face the current target; keep the loop alive only
                        # until the recheck resolves so a refinement can land.
                        command.angular.z = 0.
                        if result is not None:
                            break
                    else:
                        command.angular.z = math.copysign(.2, remaining)
                    if now-started > 40.:
                        break
                    align_pub.publish(command)
                remaining = math.atan2(math.sin(target-current_pose()[2]),
                                       math.cos(target-current_pose()[2]))
                return dict(left=remaining, pressed=pressed, target=target,
                            result=result)
            finally:
                command.angular.z = 0.
                align_pub.publish(command)
                following = False
                send((0., 0., 0.))
                last_command = time.monotonic()

        def start_problem():
            # NavFn refuses any plan whose start cell is outside 0..98 (live
            # check: cost 100 start ABORTED, cost 96 start planned). The static
            # layer cannot be cleared, so a pose on mapped furniture must be
            # walked off before the leg can be planned.
            try:
                px, py, _, _ = current_pose()
            except Exception as exc:
                return 'no pose: '+str(exc)
            for key, grid in grids.items():
                try:
                    valid_cell(grid, px, py, key+' start')
                except RuntimeError as exc:
                    return str(exc)
            return None

        def recover_blocked_start(goal, problem):
            if os.getenv('GUIDEBOT_PREPARE_FILE') and not enabled_file_present():
                raise RuntimeError('Prepared departure blocked; motion recovery requires operator departure')
            """Stay stationary; verify pose, rebuild perception and wait for a valid path."""
            nonlocal following
            following = False
            send((0., 0., 0.))
            save('recovering', recovery='blocked_start_localization',
                 start_fix=dict(problem=problem, motion_recovery=False))
            wait_for_departure_stop(stage='recovering')
            fix = wait_for_verified_geometry(force_match=True)
            save(blocked_start_fix=fix)
            while True:
                arrival_checkpoint()
                events = clear_costmaps()
                rebuilt = wait_costmap_update(tick=arrival_checkpoint)
                if rebuilt:
                    spin_until(lambda: False, 3., arrival_checkpoint)
                    qualities = sample_arrival_geometry()
                    if not qualities or not all(item.get('ok') for item in qualities):
                        fix = wait_for_verified_geometry()
                        save(blocked_start_fix=fix)
                        continue
                    px, py = current_pose()[:2]
                    try:
                        checked = precheck(goal, px, py, tick=arrival_checkpoint)
                    except RuntimeError as exc:
                        if not any(reason in str(exc) for reason in
                                   ('occupied/unknown', 'no valid path', 'planner rejected', 'outside map')):
                            raise
                        problem = str(exc)
                    else:
                        save('checking_departure', recovery='blocked_start_path_ready',
                             clear_events=events, departure_geometry_samples=qualities)
                        return checked
                save('localization_wait', recovery='blocked_start_wait_path',
                     localization_wait=True, retry_reason=problem)
                spin_until(lambda: False, retry_interval, arrival_checkpoint)

        def free_start_target():
            """Nearest map/global-free cell ahead with a free straight ray."""
            px, py, pyaw, _ = current_pose()
            feasible = []
            for radius in [.1*k for k in range(1, 10)]:
                for k in range(-33, 34):
                    bearing = pyaw+math.radians(3.*k)
                    relative = math.atan2(math.sin(bearing-pyaw),
                                          math.cos(bearing-pyaw))
                    if abs(relative) > math.radians(100.):
                        continue
                    ok = True
                    steps = int(round(radius/.05))
                    for step in range(3, steps+1):
                        rx = px+step*.05*math.cos(bearing)
                        ry = py+step*.05*math.sin(bearing)
                        for key, grid in grids.items():
                            try:
                                valid_cell(grid, rx, ry, key)
                            except RuntimeError:
                                ok = False
                                break
                        if not ok:
                            break
                    if ok:
                        feasible.append((radius+.25*abs(relative),
                                         px+radius*math.cos(bearing),
                                         py+radius*math.sin(bearing), radius))
                if feasible:
                    break
            if not feasible:
                return None
            feasible.sort()
            return feasible[0]

        def roll_until_start_ok(goal):
            """Walk off a blocked start cell, then hand the leg to Nav2 rolling.

            The planner cannot start on the cell, but the robot physically can
            leave it. Drive at a guarded 0.2 m/s toward the nearest free cell,
            keep moving while ComputePathToPose runs (tick republishes), and
            only stop feeding our own command once NavigateToPose accepted.
            Any failure stops the robot and raises for the operator.
            """
            nonlocal following, last_command
            target = free_start_target()
            if target is None:
                raise RuntimeError('start cell blocked and no free cell ahead; operator needed')
            _, tx, ty, _ = target
            following = True
            last_command = time.monotonic()
            command = Twist()
            start_xy = current_pose()[:2]
            started = time.monotonic()
            blocked_since = None
            ok = False

            def publish():
                try:
                    px, py, pyaw, _ = current_pose()
                except Exception:
                    return
                bearing = math.atan2(ty-py, tx-px)
                error = math.atan2(math.sin(bearing-pyaw), math.cos(bearing-pyaw))
                distance = math.hypot(tx-px, ty-py)
                command.linear.x = .14 if abs(error) < 1.2 and distance > .06 else 0.
                command.angular.z = max(-.35, min(.35, .9*error))
                align_pub.publish(command)

            try:
                while not stop_requested:
                    publish()
                    rclpy.spin_once(node, timeout_sec=.02)
                    now = time.monotonic()
                    reason = health_error(health.snapshot(), time.monotonic())
                    if reason:
                        raise RuntimeError('navigation telemetry became unhealthy: '+reason)
                    if not enabled_file_present():
                        raise RuntimeError('operator disarmed the tour')
                    queued = read_command()
                    if queued and queued.get('command') == 'stop':
                        consume(queued)
                        raise RuntimeError('operator stopped tour')
                    data = guard['data']
                    blocked = bool(data.get('blocked')) and data.get('reason') in (
                        'blocked_obstacle', 'obstacle_inside_footprint')
                    if blocked:
                        blocked_since = blocked_since if blocked_since is not None else now
                    else:
                        blocked_since = None
                    if blocked and now-blocked_since > 3.:
                        raise RuntimeError('start recovery blocked; operator needed')
                    moved = math.hypot(current_pose()[0]-start_xy[0],
                                       current_pose()[1]-start_xy[1])
                    if moved >= 1.2 or now-started > 12.:
                        break
                    if start_problem() is not None:
                        continue
                    try:
                        info = precheck(goal, *current_pose()[:2], tick=publish)
                    except RuntimeError as exc:
                        if ' start ' in str(exc):
                            continue
                        raise
                    if not nav2_arrival:
                        goal.pose.pose.orientation.z = math.sin(info[2]/2)
                        goal.pose.pose.orientation.w = math.cos(info[2]/2)
                    result = send_goal(goal, tick=publish)
                    ok = True
                    return info, result
            finally:
                if not ok:
                    command.linear.x = command.angular.z = 0.
                    align_pub.publish(command)
                    following = False
                    send((0., 0., 0.))
                    spin_until(lambda: False, .2)
            raise RuntimeError('start cell still blocked after a 1.2 m walk; operator needed')

        def startup_clear_costmaps():
            """Clear once while disarmed; require fresh perception before planning."""
            if following or enabled_file_present():
                raise RuntimeError('startup clear requires disarmed motion')
            save('warming', startup_clear=dict(stage='clearing'))
            if not spin_until(lambda:all(c.service_is_ready() for c in costmap_clear.values()),10.):
                raise RuntimeError('Costmap clear services unavailable')
            events = clear_costmaps()
            if set(events) != {'global:cleared', 'local:cleared'}:
                save(startup_clear=dict(stage='failed', events=events))
                raise RuntimeError('startup costmap clear failed: '+str(events))
            cleared_at = time.monotonic()
            initial_grid_seq = grid_seq['global']
            stable_since = [None]

            def rebuilt_and_healthy():
                now = time.monotonic()
                if following or enabled_file_present():
                    raise RuntimeError('motion enabled during startup costmap rebuild')
                endpoints_ready = ready()
                if health_error(health.snapshot(), time.monotonic()) is not None:
                    stable_since[0] = None
                    return False
                if stable_since[0] is None:
                    stable_since[0] = now
                return (now-cleared_at >= 3.
                        and now-stable_since[0] >= 2.
                        and endpoints_ready
                        and grid_seq['global'] >= initial_grid_seq+2)

            if not spin_until(rebuilt_and_healthy, 12.):
                save(startup_clear=dict(stage='failed', events=events))
                raise RuntimeError('startup costmap rebuild/perception not ready')
            save('warming', startup_clear=dict(stage='ready', events=events,
                 refill_seconds=round(time.monotonic()-cleared_at, 2)))
            print('[tour09] startup costmaps cleared; perception refilled; motion remains disarmed',
                  flush=True)

        startup_clear_costmaps()
        if not spin_until(ready, 15):
            raise RuntimeError('sensors/localization/guard/action not ready')
        if not spin_until(lambda: turn_guard_process.poll() is None and
                          time.monotonic()-turn_guard_status['stamp'] < 1.5, 5.):
            raise RuntimeError('arrival turn guard did not become ready')
        if any(item.node_name != node.get_name() for item in
               node.get_subscriptions_info_by_topic('/guidebot/nav2/guard_cmd_vel')):
            raise RuntimeError('another guarded velocity consumer exists; refuse tour')

        if turn_test:
            departure_phase[0]=True
            wait_for_departure_stop(stage='checking_turn_start',arrival=True)
            departure_phase[0]=False
            from turn_only import run_turn_only
            run_turn_only(points[0], float(os.environ['GUIDEBOT_TURN_DEGREES']),
                float(os.getenv('GUIDEBOT_TURN_TIMEOUT','30')), save=save, spin_until=spin_until,
                enabled=enabled_file_present, current_pose=current_pose, align=align,
                wait_stopped=lambda:wait_for_departure_stop(stage='turn_settling',arrival=True),
                read_command=read_command, consume=consume, stopped=lambda:stop_requested,
                checkpoint=arrival_checkpoint, spin=lambda:rclpy.spin_once(node,timeout_sec=.02))
            return
        # Inform MPPI of the same limit enforced on outgoing travel commands;
        # do not fabricate forward movement when the controller returns zero.
        speed_scope05=SessionSpeedLimit(node)
        save(speed_limit05_active=True,travel_speed_limit_mps=TRAVEL_SPEED_MPS)
        speed_scope05.start(lambda:rclpy.spin_once(node,timeout_sec=.05),
                            stopped=lambda:stop_requested)

        for offset, point in enumerate(points):
            index = start_index+offset
            clear_leg_state(state)
            final_deadline = None
            final_translation_since = None
            crowd_cached[0] = None
            crowd_recheck[0] = None
            geometry_match_budget[0] = leg_restarts
            corridor_stats['path'] = [(station['x'], station['y']) for station in route]
            following = False
            prepare_file = os.getenv('GUIDEBOT_PREPARE_FILE') if index == start_index else None
            save('checking_departure', point=point['id'], index=index+1, total=total)
            if not prepare_file:
                departure_phase[0] = index == start_index
                wait_for_departure_stop()
                refresh_departure_costmaps()
                departure_phase[0] = False
            x, y, yaw, _ = current_pose()
            target = point
            goal = goal_pose(point)
            start_fix = None
            rolled_future = None
            try:
                if prepare_file:
                    (length, path_points, approach, initial) = precheck(goal, x, y)
                    precheck_clear = None
                else:
                    (length, path_points, approach, initial), precheck_clear = precheck_with_clear(goal, x, y)
            except RuntimeError as exc:
                if prepare_file:
                    raise
                text = str(exc)
                if ' start ' in text:
                    start_fix = dict(problem=text, motion_recovery=False)
                    length, path_points, approach, initial = recover_blocked_start(goal, text)
                    x, y, yaw, _ = current_pose()
                    precheck_clear = ['localized_start']
                else:
                    # A person or pallet parked on the captured station leaves
                    # the goal cell inflated (99) and NavFn refuses the leg.
                    # Retarget to the nearest reachable stand instead.
                    stand = None
                    if goal_fallback == 'nearest':
                        stand = find_substitute_goal(point, x, y)
                    if stand is None and retry_window > 0:
                        # Still refused: keep retrying for retry_window seconds
                        # instead of exiting the tour on the first block.
                        stand = wait_for_leg(point, x, y)
                    if stand is None:
                        raise
                    target, (length, path_points, approach, initial), tries = stand
                    goal = goal_pose(target)
                    precheck_clear = (['substitute:'+str(tries)] if tries
                                      else ['retry_clear'])
            if not nav2_arrival:
                goal.pose.pose.orientation.z = math.sin(approach/2)
                goal.pose.pose.orientation.w = math.cos(approach/2)
            leg_limit = min(900., 120.+80.*length)
            if rolled_future is not None:
                save('navigating', point=point['id'], index=index+1, total=total,
                     time_limit_s=round(leg_limit, 1), replans=0, start_fix=start_fix)
                result_future = rolled_future
            else:
                if prepare_file:
                    from arrival_stability import ArrivalStability
                    from departure_gate import committed
                    from localization_confirmation import ConfirmationLease

                    after_ns = node.get_clock().now().nanoseconds
                    checker = ArrivalStability(after_ns)
                    arrival_stability[0] = checker
                    departure_phase[0] = True
                    try:
                        with ConfirmationLease('arrival', after_ns=after_ns):
                            save('prepared', point=point['id'], index=index+1, total=total)

                            def commit_ready():
                                queued = read_command()
                                if queued and queued.get('command') == 'stop':
                                    raise RuntimeError('Prepared navigation cancelled')
                                return committed(prepare_file, run_tag)

                            if not spin_until(commit_ready, 180.):
                                raise RuntimeError('Prepared departure commit timed out')
                            if not spin_until(lambda: checker.status(time.monotonic())['stable'], 3.,
                                              arrival_checkpoint):
                                raise RuntimeError('Departure odometry/AMCL did not stabilize within 3 seconds')
                            arrival_checkpoint()
                            px, py, yaw, _ = current_pose()
                            # Reuse the preview only if its start and corridor still agree
                            # with the current estimate and latest global costmap.
                            try:
                                if math.hypot(px-x, py-y) > .05:
                                    raise RuntimeError('Prepared path start moved')
                                for key, grid in grids.items():
                                    valid_cell(grid, px, py, key+' start')
                                for path_x, path_y in corridor_stats['path']:
                                    valid_cell(grids['global'], path_x, path_y, 'prepared path')
                            except RuntimeError:
                                (length, path_points, approach, initial) = precheck(
                                    goal, px, py, tick=arrival_checkpoint)
                            if not checker.status(time.monotonic())['stable']:
                                raise RuntimeError('Departure estimate lost stability during path check')
                    finally:
                        arrival_stability[0] = None
                        departure_phase[0] = False
                    if not nav2_arrival:
                        goal.pose.pose.orientation.z = math.sin(approach/2)
                        goal.pose.pose.orientation.w = math.cos(approach/2)
                save('ready_for_enable', point=point['id'], index=index+1, total=total,
                     path_length_m=round(length, 2), path_points=path_points,
                     approach_yaw=round(approach, 3), captured_yaw=round(point['yaw'], 3),
                     time_limit_s=round(leg_limit, 1), forward_cap=cap,
                     precheck_clear=precheck_clear, prealign=None, start_fix=start_fix,
                     corridor=(round(corridor_stats.get('lateral', 0.), 2),
                               round(corridor_stats.get('limit', 0.), 2)),
                     substituted=(target is not point),
                     offset_m=round(math.hypot(target['x']-point['x'],
                                               target['y']-point['y']), 2),
                     goal_xy=(round(target['x'], 3), round(target['y'], 3)))
                if index == start_index:
                    if not spin_until(enabled_file_present, 10):
                        raise RuntimeError('operator enable timeout')
                error = math.atan2(math.sin(initial-current_pose()[2]),
                                   math.cos(initial-current_pose()[2]))
                if abs(error) > .2:
                    save('aligning', point=point['id'], index=index+1, total=total,
                         target_yaw=round(initial, 3), yaw_error=round(error, 3),
                         time_limit_s=round(leg_limit, 1))
                    left, _ = align(initial, 120.)
                    save('aligned', point=point['id'], index=index+1, total=total,
                         yaw_error=round(left, 3))
                    problem = start_problem()
                    if problem is not None:
                        if prepare_file:
                            raise RuntimeError('Departure path blocked after alignment: '+problem)
                        # The G1 turn is not a true pivot; a big turn can walk
                        # the base onto mapped furniture. Recover before plan.
                        start_fix = dict(problem=problem, motion_recovery=False)
                        save('navigating', point=point['id'], index=index+1,
                             total=total, start_fix=start_fix)
                        length, path_points, approach, initial = recover_blocked_start(goal, problem)
                        leg_limit = min(900., 120.+80.*length)
                result_future = (rolled_future if rolled_future is not None
                                 else send_goal(goal))
            leg_started = time.monotonic()
            leg_start_pos = (odom['x'], odom['y'])
            blocked_since, resends = None, 0
            leg_restart_n = 0
            nav2_status = None
            clears, last_clear, reloc_leg = 0, 0., False
            subs, last_sub_t = 0, 0.
            last_move = time.monotonic()
            last_pos = (odom['x'], odom['y'])
            last_yaw = odom.get('yaw', 0.)
            last_progress = time.monotonic()
            near_since = None
            speed_ema, speed_pos, speed_t = 0., (odom['x'], odom['y']), time.monotonic()
            save('navigating', point=point['id'], index=index+1, total=total,
                 time_limit_s=round(leg_limit, 1), replans=0, start_fix=start_fix)
            degraded_arrival = None
            progress_position = last_pos
            last_translation = last_move
            while not stop_requested:
                rclpy.spin_once(node, timeout_sec=.02)
                now = time.monotonic()
                reason = health_error(health.snapshot(), time.monotonic())
                if reason == 'localization_unconfirmed':
                    result_future = recover_localization(goal, result_future)
                    resumed = time.monotonic()
                    leg_started += resumed-now
                    if final_deadline is not None:
                        final_deadline += resumed-now
                    blocked_since = near_since = None
                    last_move = last_progress = last_translation = resumed
                    last_pos = progress_position = (odom['x'], odom['y'])
                    last_yaw = odom.get('yaw', 0.)
                    speed_ema, speed_pos, speed_t = 0., last_pos, resumed
                    save('navigating', recovery='localization_resumed')
                    continue
                if reason:
                    raise RuntimeError('navigation telemetry became unhealthy: '+reason)
                if not enabled_file_present():
                    raise RuntimeError('operator disarmed the tour')
                command = read_command()
                if command and command.get('command') == 'stop':
                    consume(command)
                    raise RuntimeError('operator stopped tour')
                # Check scan/map geometry only at positional arrival below.
                # Motion-time mismatch must not cancel an otherwise active leg.
                data = guard['data']
                blocked = bool(data.get('blocked')) and data.get('reason') in (
                    'blocked_obstacle', 'obstacle_inside_footprint')
                if blocked:
                    blocked_since = blocked_since if blocked_since is not None else now
                else:
                    blocked_since = None
                blocked_for = now-blocked_since if blocked_since is not None else 0.
                moved = (math.hypot(odom['x']-last_pos[0], odom['y']-last_pos[1]) > .1
                         or angle_difference(odom.get('yaw', 0.), last_yaw) > .08)
                if moved:
                    last_move, last_pos = now, (odom['x'], odom['y'])
                    last_yaw = odom.get('yaw', 0.)
                stalled = now-last_move
                if math.hypot(odom['x']-progress_position[0], odom['y']-progress_position[1]) > .1:
                    progress_position = (odom['x'], odom['y'])
                    last_translation = now
                nav_completed = False
                status = result_future.result().status if result_future.done() else None
                if status == 6 and not nav_completed:
                    following = False
                    arrival_checkpoint()
                    save('recovering', recovery='nav2_aborted_waiting_for_stop', nav2_status=status)
                    remaining = max(0., 10.-(now-last_translation))
                    spin_until(lambda: False, remaining, arrival_checkpoint)
                    degraded_arrival = 'nav2_aborted'
                    break
                if status is not None and not nav_completed:
                    if status != 4:
                        raise RuntimeError('Nav2 ended with status '+str(status))
                    nav_completed = True
                # The G1 cannot hold a fine yaw (bridge floor 0.6 rad/s), so the
                # goal's final-yaw check can bang-bang for ~20 s. Position is
                # what the tour needs; stop here and let the arrival dwell do
                # one continuous pre-align turn instead.
                near_distance = None
                px = py = pyaw = None
                try:
                    px, py, pyaw = current_pose()[:3]
                except Exception:
                    pass
                if px is not None:
                    near_distance = math.hypot(px-target['x'], py-target['y'])
                    if near_distance <= arrive_radius:
                        near_since = near_since if near_since is not None else now
                    else:
                        near_since = None
                    step = math.hypot(odom['x']-speed_pos[0],
                                      odom['y']-speed_pos[1])
                    if step > 1e-4 and now-speed_t > 1e-3:
                        speed_ema = .8*speed_ema+.2*min(1.5, step/(now-speed_t))
                        speed_pos, speed_t = (odom['x'], odom['y']), now
                    # The helper needs ~3 s of scans; ask during the final
                    # approach so the bearing is ready when the robot settles.
                    if (crowd_mode != 'off' and crowd_pending[0] is None
                            and near_distance <= min(5., arrive_radius+4.*max(speed_ema, .2))):
                        crowd_pending[0] = crowd_begin(crowd_timeout)
                if nav2_arrival and nav_completed and near_distance is None:
                    raise RuntimeError('Nav2 到站后缺少当前位姿')
                if nav2_arrival and near_distance is not None:
                    if final_deadline is None and (nav_completed or near_distance <= .55):
                        final_deadline = now + 20.
                        save(final_approach_started_monotonic=now)
                    if final_deadline is not None and now >= final_deadline:
                        raise RuntimeError('末段对位超时，已停车。位置误差 {:.2f} m，朝向误差 {:.2f} rad。'.format(
                            near_distance, wrap(target['yaw']-pyaw)))
                    if nav_completed or near_distance <= .15:
                        following = False
                        send((0., 0., 0.))
                        if nav_completed:
                            nav2_status = result_future.result().status
                        else:
                            cancellation = goal_handle.cancel_goal_async()
                            if not spin_until(cancellation.done, 2., arrival_checkpoint):
                                raise RuntimeError('末段对位未收到 Nav2 取消确认')
                            if not spin_until(result_future.done, 2., arrival_checkpoint):
                                raise RuntimeError('末段对位未等到 Nav2 停止')
                            nav2_status = result_future.result().status
                            if nav2_status not in (4, 5):
                                raise RuntimeError('Nav2 ended before final alignment: '+str(nav2_status))
                        save('checking_arrival',
                             nav2_status=nav2_status, arrival_policy='recorded_pose_settled')
                        x, y, yaw = finish_station_after_turn(goal, target, None, None, settle_timeout=3., measure_only=True)
                        distance = math.hypot(x-target['x'], y-target['y'])
                        if distance <= .15 and abs(wrap(yaw-target['yaw'])) > .2:
                            save('aligning', arrival_alignment='in_place')
                            remaining_time = final_deadline - time.monotonic()
                            if remaining_time <= 0:
                                raise RuntimeError('末段对位超时，已停车')
                            align(target['yaw'], min(6., remaining_time), stop_angle=.16)
                            x, y, yaw = finish_station_after_turn(goal, target, None, None, settle_timeout=3., measure_only=True)
                            distance = math.hypot(x-target['x'], y-target['y'])
                        yaw_error = wrap(yaw-target['yaw'])
                        save(arrival_pose=dict(x=x, y=y, yaw=yaw),
                             arrival_target=dict(x=target['x'], y=target['y'], yaw=target['yaw']),
                             distance_m=distance, yaw_error_rad=yaw_error)
                        if distance <= .15 and abs(yaw_error) <= .2:
                            save(arrival_estimate_stable=True, arrival_position_verified=True)
                            break
                        raise RuntimeError('末段验收未通过，已停车。位置误差 {:.2f} m，朝向误差 {:.2f} rad。'.format(
                            distance, yaw_error))
                if crowd_pending[0] is not None and crowd_mode == 'apply':
                    try:
                        completed = json.loads(crowd_result.read_text())
                    except (OSError, ValueError):
                        completed = {}
                    if completed.get('seq') == crowd_pending[0]:
                        if completed.get('ok'):
                            crowd_cached[0] = completed
                        crowd_pending[0] = crowd_begin(crowd_timeout)
                # Purely positional, reference-style tolerance (0.60 m): the
                # tour only needs the robot near the station, and the arrival
                # dwell aligns the heading in one continuous turn. Requiring
                # the tight 0.18 m ring fights the turn-floor limit cycle.
                settled = nav_completed or (near_since is not None and now-near_since >= arrive_hold)
                if settled and not nav2_arrival:
                    following = False
                    send((0., 0., 0.))
                    arrival_stopped[0] = time.monotonic()
                    future = goal_handle.cancel_goal_async()
                    if not spin_until(future.done, 2, arrival_checkpoint):
                        raise RuntimeError('arrival goal cancellation timeout')
                    # Do not block the first audience turn on static scans,
                    # pose matching or costmap refill. Full verification runs
                    # after facing and before declaring/advancing the station.
                    save('facing_arrival', arrival_validation_pending=True)
                    gx, gy = current_pose()[:2]
                    near_distance = math.hypot(gx-target['x'], gy-target['y'])
                    if near_distance > arrive_radius:
                        if leg_restart_n >= leg_restarts:
                            raise RuntimeError('pose shifted outside arrival radius; operator needed')
                        leg_restart_n += 1
                        crowd_pending[0] = None
                        crowd_transform[0] = None
                        length, path_points, approach, initial = recover_aborted_goal(goal, leg_restart_n)
                        goal.pose.header.stamp = node.get_clock().now().to_msg()
                        result_future = send_goal(goal)
                        near_since, blocked_since = None, None
                        last_move = time.monotonic()
                        last_pos = (odom['x'], odom['y'])
                        last_yaw = odom.get('yaw', 0.)
                        save('navigating', recovery='arrival_pose_shifted',
                             restarts=leg_restart_n, distance_m=near_distance)
                        continue
                    save('navigating', point=point['id'], index=index+1, total=total,
                         cancel_xy=round(near_distance, 2), recovery='cancel_xy')
                    break
                if blocked_for >= 10. or now-last_translation >= 10.:
                    degraded_arrival = 'obstacle_blocked' if blocked_for >= 10. else 'no_translation'
                    break
                if should_refresh(stalled,blocked_for,blocked,clears,last_clear,now):
                    events = clear_costmaps()
                    wait_costmap_update()
                    clears += 1
                    last_clear = time.monotonic()
                    save('navigating', point=point['id'], index=index+1, total=total,
                         blocked_s=round(blocked_for, 1), stalled_s=round(stalled, 1),
                         clears=clears, clear_events=events, recovery='clear')
                if (px is not None and subs < 2 and now-last_sub_t > 12.
                        and (blocked_for > 12. or stalled > 12.)):
                    # The station itself turned lethal mid-leg (run 174646: p1
                    # refused every replan for 42 s), so no resend can succeed.
                    # Retarget to the nearest reachable stand from the live
                    # pose; start-cell checks are relaxed because the pose may
                    # itself sit on an inflated cell.
                    subs += 1
                    last_sub_t = now
                    crowd_pending[0] = None
                    future = goal_handle.cancel_goal_async()
                    spin_until(future.done, 2, lambda: send((0., 0., 0.)))
                    spin_until(lambda: False, .5, lambda: send((0., 0., 0.)))
                    stand = None
                    if goal_fallback == 'nearest':
                        stand = find_substitute_goal(
                            point, px, py, tick=lambda: send((0., 0., 0.)),
                            strict_start=False, heading=pyaw)
                    if stand is not None:
                        target, (length, path_points, approach, initial), _ = stand
                        goal = goal_pose(target)
                        if not nav2_arrival:
                            goal.pose.pose.orientation.z = math.sin(approach/2)
                            goal.pose.pose.orientation.w = math.cos(approach/2)
                        leg_limit = min(900., 120.+80.*length)
                        result_future = send_goal(goal)
                        blocked_since, resends = None, 0
                        clears, last_clear, reloc_leg = 0, 0., False
                        near_since = None
                        last_move, last_pos = time.monotonic(), (odom['x'], odom['y'])
                        last_yaw = odom.get('yaw', 0.)
                        save('navigating', point=point['id'], index=index+1,
                             total=total, substituted=True, subs=subs,
                             offset_m=round(math.hypot(target['x']-point['x'],
                                                       target['y']-point['y']), 2),
                             goal_xy=(round(target['x'], 3), round(target['y'], 3)),
                             time_limit_s=round(leg_limit, 1),
                             recovery='substitute_midleg')
                    else:
                        result_future = send_goal(goal)
                        blocked_since = None
                        near_since = None
                        last_move, last_pos = time.monotonic(), (odom['x'], odom['y'])
                        last_yaw = odom.get('yaw', 0.)
                        save('navigating', point=point['id'], index=index+1,
                             total=total, subs=subs, recovery='substitute_failed')
                    continue
                if (blocked_for > 16. or stalled > 16.) and not reloc_leg:
                    reloc_leg = True
                    fix = relocalize('stall', None, 15.)
                    if fix.get('applied'):
                        clear_costmaps()
                        wait_costmap_update()
                    save('navigating', point=point['id'], index=index+1, total=total,
                         reloc=dict(reason=fix.get('reason'),
                                    applied=bool(fix.get('applied')),
                                    verified=bool(fix.get('verified')),
                                    delta=fix.get('delta'), gain=fix.get('gain')),
                         recovery='relocalize')
                if (blocked_for > 20. or stalled > 25.) and resends < 2:
                    future = goal_handle.cancel_goal_async()
                    spin_until(future.done, 2)
                    spin_until(lambda: False, .5)
                    result_future = send_goal(goal)
                    resends += 1
                    blocked_since = None
                    last_move, last_pos = time.monotonic(), (odom['x'], odom['y'])
                    last_yaw = odom.get('yaw', 0.)
                    save('navigating', point=point['id'], index=index+1, total=total,
                         replans=resends, time_limit_s=round(leg_limit, 1))
                    continue
                if blocked_for > 40. or stalled > 45.:
                    if leg_restart_n >= leg_restarts:
                        raise RuntimeError('path blocked; operator needed')
                    leg_restart_n += 1
                    # Instead of exiting the tour, drop the stuck goal, clear
                    # the costmaps, relocalize once and re-send the same goal.
                    # Bounded by --leg-restarts; host --max-tour-seconds still
                    # caps the whole run.
                    crowd_pending[0] = None
                    future = goal_handle.cancel_goal_async()
                    spin_until(future.done, 2, lambda: send((0., 0., 0.)))
                    spin_until(lambda: False, .5, lambda: send((0., 0., 0.)))
                    clear_costmaps()
                    wait_costmap_update(tick=lambda: send((0., 0., 0.)))
                    fix = relocalize('stall', None, 15.)
                    if fix.get('applied'):
                        clear_costmaps()
                        wait_costmap_update(tick=lambda: send((0., 0., 0.)))
                    result_future = send_goal(goal)
                    blocked_since, resends = None, 0
                    clears, last_clear, reloc_leg = 0, 0., False
                    subs, last_sub_t = 0, 0.
                    near_since = None
                    leg_started = time.monotonic()
                    leg_start_pos = (odom['x'], odom['y'])
                    last_move = time.monotonic()
                    last_pos = (odom['x'], odom['y'])
                    last_yaw = odom.get('yaw', 0.)
                    save('navigating', point=point['id'], index=index+1, total=total,
                         restarts=leg_restart_n, recovery='leg_restart',
                         time_limit_s=round(leg_limit, 1),
                         reloc=dict(reason=fix.get('reason'),
                                    applied=bool(fix.get('applied')),
                                    verified=bool(fix.get('verified')),
                                    delta=fix.get('delta'), gain=fix.get('gain')))
                    continue
                if now-last_progress >= 2.:
                    save('navigating', point=point['id'], index=index+1, total=total,
                         blocked_s=round(blocked_for, 1), stalled_s=round(stalled, 1),
                         odom_m=round(math.hypot(odom['x']-leg_start_pos[0],
                                                 odom['y']-leg_start_pos[1]), 2),
                         replans=resends)
                    last_progress = now
                if now-leg_started > leg_limit:
                    raise RuntimeError('leg time limit reached')
                if (last_command is None and now-enabled_at > 1.5) or (
                        last_command is not None and now-last_command > .25):
                    raise RuntimeError('velocity input missing; stop')
            if stop_requested:
                raise RuntimeError('operator stopped tour')
            following = False
            send((0., 0., 0.))
            try:
                gx, gy, _, _ = current_pose()
                distance = math.hypot(gx-target['x'], gy-target['y'])
            except Exception:
                distance = None
            if degraded_arrival is not None:
                arrival_checkpoint()
                if not result_future.done():
                    cancellation = goal_handle.cancel_goal_async()
                    if not spin_until(cancellation.done, 2., arrival_checkpoint):
                        raise RuntimeError('blocked arrival goal cancellation timeout')
                    if not spin_until(result_future.done, 2., arrival_checkpoint):
                        raise RuntimeError('blocked arrival goal did not stop')
                wait_for_departure_stop(stage='checking_arrival', arrival=True)
                arrival_stopped[0] = time.monotonic()
                crowd_pending[0] = None
                crowd_recheck[0] = None
                save('presenting', arrival_policy='blocked_in_place',
                     blocked_arrival_reason=degraded_arrival, arrival_target_yaw=point['yaw'],
                     arrival_turn_status='turning')
                try:
                    align(point['yaw'], 12., local_reference=True)
                    save(arrival_turn_status='completed')
                except RuntimeError as exc:
                    if str(exc) not in ('alignment blocked; operator needed',
                                        'alignment timed out before reaching its heading',
                                        'alignment made no odometry progress for 8 seconds; stopped'):
                        raise
                    save(arrival_turn_status='incomplete', arrival_turn_reason=str(exc))
                wait_for_departure_stop(stage='checking_arrival', arrival=True)
                gx, gy, yaw, _ = current_pose()
                distance = math.hypot(gx-point['x'], gy-point['y'])
                save(arrival_pose=dict(x=gx, y=gy, yaw=yaw), distance_m=distance,
                     arrival_yaw_error_rad=wrap(point['yaw']-yaw),
                     arrival_position_verified=False)
            arrived_wall = time.time()
            save('presenting',
                 point=point['id'], index=index+1, total=total,
                 distance_m=distance, replans=resends, auto_continue=auto_continue)
            next_at = time.monotonic()+2.5 if auto_continue else math.inf
            pressed = False
            presented = False
            crowd = {}
            approach_crowd = {}
            prefetch = {}
            crowd_recheck[0] = None
            reassess = None
            source = None
            final_yaw = None
            left = None
            if degraded_arrival is None and crowd_mode != 'off':
                if crowd_mode == 'apply':
                    try:
                        reference = map_odom_pose()
                    except Exception:
                        reference = None
                    crowd = read_prefetch(crowd_result, crowd_pending[0], time.time(),
                                          crowd_transform[0], reference,
                                          (odom['x'], odom['y'], odom['yaw']), current_pose()[2])
                    if not crowd.get('ok') and crowd_cached[0]:
                        from tour_policy070401 import read_observation
                        cached = read_observation(crowd_cached[0], time.time(),
                            (odom['x'], odom['y'], odom['yaw']), current_pose()[2])
                        if cached.get('ok'):
                            crowd = cached
                    crowd_pending[0] = None
                    approach_crowd = dict(crowd)
                    save(crowd_sample_window_s=0., crowd_lookup_limit_s=0.,
                         arrival_to_decision_s=round(time.monotonic()-arrival_stopped[0], 3),
                         arrival_turn_status='choosing_facing')
                elif crowd_pending[0] is not None:
                    # Usually already collected during the approach; wait at
                    # most ~1 s for the tail of the scan window.
                    wait_left = max(1., 4.-(time.monotonic()-crowd_started[0]))
                    crowd = crowd_await(crowd_pending[0], wait_left)
                    crowd_pending[0] = None
                elif crowd_mode == 'report':
                    crowd = crowd_heading(crowd_timeout)
                stamp = crowd.get('stamp')
                stale = (crowd.get('ok') and isinstance(stamp, (int, float))
                         and time.time()-stamp > 6.)
                if crowd.get('reason') == 'timeout' or stale:
                    # Missing or stale (long detour/stall). Report mode
                    # re-estimates blocking as before; apply mode turns first
                    # and lets the recheck refine, using whatever bearing the
                    # prefetch had as the provisional target.
                    if crowd_mode == 'report':
                        crowd = crowd_heading(crowd_timeout)
                    else:
                        crowd = dict(crowd)
                prefetch = dict(crowd)
                save('presenting',
                     point=point['id'], index=index+1, total=total,
                     distance_m=distance, replans=resends,
                     auto_continue=auto_continue,
                     crowd=dict(ok=bool(crowd.get('ok')), reason=crowd.get('reason'),
                                heading=crowd.get('heading'),
                                best_heading=crowd.get('best_heading'),
                                people=crowd.get('people'),
                                confidence=crowd.get('confidence'),
                                frames=crowd.get('frames'),
                                support=crowd.get('support'),
                                points=crowd.get('points'),
                                range_m=crowd.get('range_m'),
                                detector=crowd.get('detector'),
                                geometry=crowd.get('geometry')))
                save(crowd_temporal_coverage=crowd.get('temporal_coverage'))
                if crowd_mode == 'apply':
                    final_yaw, source = choose_facing(point, crowd, crowd_fallback)
                    if source != 'crowd':
                        crowd_recheck[0] = crowd_begin(crowd_timeout)
                    crowd_cached[0] = None
                    save(arrival_turn_status='ready' if final_yaw is not None else 'no_facing_target',
                         crowd_source=source)
                    if final_yaw is not None:
                        try:
                            needs_turn = abs(wrap(final_yaw-current_pose()[2])) > .2
                            save(arrival_to_turn_request_s=round(
                                time.monotonic()-arrival_stopped[0], 3) if needs_turn else None,
                                arrival_turn_status='turning' if needs_turn else 'already_facing')
                            left, pressed = present(final_yaw)
                            presented = True
                            if state.get('crowd_source') == 'crowd_recheck':
                                source = 'crowd_recheck'
                                final_yaw = state['crowd_recheck_result']['heading']
                                crowd = state['crowd_recheck_result']
                            save('presenting', point=point['id'], index=index+1, total=total,
                                 distance_m=distance, crowd_turn=round(left, 3),
                                 crowd_source=source,
                                 arrival_turn_status=('pending_position_verification' if abs(left) > .2
                                     else 'completed' if needs_turn else 'already_facing'))
                        except RuntimeError as exc:
                            if 'alignment blocked' not in str(exc):
                                raise
                            save('presenting', point=point['id'], index=index+1, total=total,
                                 distance_m=distance, crowd_turn='blocked',
                                 crowd_source=source, arrival_turn_status='blocked')
            if degraded_arrival is None and not nav2_arrival and crowd_mode == 'off':
                final_yaw = point['yaw']
                source = 'recorded_yaw'
                needs_turn = abs(wrap(final_yaw-current_pose()[2])) > .2
                save('presenting', arrival_heading_source=source,
                     arrival_target_yaw=final_yaw,
                     arrival_turn_status='turning' if needs_turn else 'already_facing')
                if needs_turn:
                    left, _ = align(final_yaw, 30., local_reference=True)
                    save(arrival_turn_status='completed', arrival_yaw_error_rad=left)
            correction_pressed = False
            if degraded_arrival is None and not nav2_arrival:
                distance, final_yaw, correction_pressed = finish_station_after_turn(
                    goal, target, final_yaw, source)
            if state.get('crowd_source') == 'crowd_recheck':
                source = 'crowd_recheck'
                crowd = state['crowd_recheck_result']
            pressed = pressed or correction_pressed
            save(arrival_validation_pending=False)
            if degraded_arrival is None and crowd_mode != 'off':
                entry = dict(run=run_tag, point=point['id'], index=index+1,
                             audience_observation=crowd,
                             detector='070401', tour_variant='070401', sample_phase='approach_prefetch',
                             stop_monotonic=arrival_stopped[0],
                             decision_latency_s=state.get('arrival_to_decision_s'),
                             turn_request_latency_s=state.get('arrival_to_turn_request_s'),
                             approach=approach_crowd,
                             geometry=crowd.get('geometry'),
                             wall=round(arrived_wall, 3),
                             prefetch=dict(ok=bool(prefetch.get('ok')),
                                           reason=prefetch.get('reason'),
                                           heading=prefetch.get('heading'),
                                           best_heading=prefetch.get('best_heading'),
                                           confidence=prefetch.get('confidence'),
                                           frames=prefetch.get('frames'),
                                           support=prefetch.get('support'),
                                           points=prefetch.get('points'),
                                           range_m=prefetch.get('range_m'),
                                           pose=prefetch.get('pose')),
                             reassess=None, source=source,
                             final_yaw=(round(final_yaw, 3)
                                        if isinstance(final_yaw, (int, float)) else None),
                             crowd_turn=(round(left, 3)
                                         if isinstance(left, (int, float)) else left),
                             presented=presented)
                if isinstance(reassess, dict) and reassess:
                    entry['reassess'] = dict(ok=bool(reassess.get('ok')),
                                             reason=reassess.get('reason'),
                                             heading=reassess.get('heading'),
                                             best_heading=reassess.get('best_heading'),
                                             confidence=reassess.get('confidence'),
                                             frames=reassess.get('frames'),
                                             support=reassess.get('support'),
                                             points=reassess.get('points'),
                                             range_m=reassess.get('range_m'),
                                             pose=reassess.get('pose'))
                try:
                    with Path(status_path).with_name('crowd_history.jsonl').open('a') as stream:
                        stream.write(json.dumps(entry, allow_nan=False)+'\n')
                except (OSError, ValueError):
                    pass
            save('arrived', point=point['id'], index=index+1, total=total,
                 distance_m=distance, replans=resends, auto_continue=auto_continue)
            last_progress = time.monotonic()
            while not stop_requested:
                rclpy.spin_once(node, timeout_sec=.05)
                now = time.monotonic()
                reason = health_error(health.snapshot(), time.monotonic())
                if reason:
                    raise RuntimeError('navigation telemetry became unhealthy: '+reason)
                if not enabled_file_present():
                    raise RuntimeError('operator disarmed the tour')
                command = read_command()
                if command:
                    if command.get('written', 0.) < arrived_wall-.2:
                        consume(command)
                    elif command.get('command') == 'next':
                        consume(command)
                        break
                    elif command.get('command') == 'stop':
                        consume(command)
                        raise RuntimeError('operator stopped tour')
                # Every station, including the final one, waits for narration release.
                if now-last_progress >= 2.:
                    save('arrived', point=point['id'], index=index+1, total=total,
                         distance_m=distance, replans=resends)
                    last_progress = now
            if stop_requested:
                raise RuntimeError('operator stopped tour')
        save('finishing', reason='route complete')
    except Exception as exc:
        save('finishing', error=str(exc), health_failure=health.last_failure
             if health_error(health.snapshot(), time.monotonic()) else None)
    finally:
        following = False
        try:
            send((0., 0., 0.))
            if goal_handle is not None:
                future = goal_handle.cancel_goal_async()
                spin_until(future.done, 2)
            spin_until(lambda: False, .4)
            if speed_scope05 is not None:
                try:
                    speed_scope05.reset(lambda:rclpy.spin_once(node,timeout_sec=.1))
                    save(speed_limit05_active=False,speed_limit05_restored=True)
                except Exception as error:
                    save(speed_limit05_restore_error=type(error).__name__)
            save('done')
        finally:
            if helper is not None:
                helper.terminate()
                try:
                    helper.wait(timeout=3.)
                except subprocess.TimeoutExpired:
                    helper.kill()
            if crowd_helper is not None:
                crowd_helper.terminate()
                try:
                    crowd_helper.wait(timeout=3.)
                except subprocess.TimeoutExpired:
                    crowd_helper.kill()
            if turn_guard_process is not None:
                turn_guard_process.terminate()
                try:
                    turn_guard_process.wait(timeout=3.)
                except subprocess.TimeoutExpired:
                    turn_guard_process.kill()
            if turn_guard_log is not None:
                turn_guard_log.close()
            timer.cancel()
            if diagnostics is not None:diagnostics.close()
            health.close()
            node.destroy_node()
            rclpy.shutdown()
            sock.close()


def main():
    from bridge_enable import set_enabled
    from tour_policy070401 import validate_audience_points
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nav2-arrival', action='store_true', help='Use recorded pose with guarded final alignment')
    parser.add_argument('--turn-only-degrees',type=float,help='Standalone relative turn; bypasses route driving and narration')
    parser.add_argument('--turn-health-mode',choices=['independent','shared'],default='independent')
    parser.add_argument('--turn-timeout',type=float,default=30.)
    parser.add_argument('--bootstrap-file', help='Run-fenced read-only startup acknowledgement')
    parser.add_argument('--prepare-file', help='Two-phase departure gate; no velocity control before explicit commit')
    parser.add_argument('--check-route', action='store_true',
                        help='validate route and audience headings, then exit without ROS or motion')
    parser.add_argument('--run-tag', required=False)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--snap-forward-cap', action='store_true')
    parser.add_argument('--expected-fsm', type=int, default=801)
    parser.add_argument('--max-forward', type=float, choices=[.2, .4, .5, .8], default=.4,
                        help='bridge forward cap; .4 is the 05 stack ceiling, '
                             '.8 needs the 06 speed stack')
    parser.add_argument('--turn-floor', type=float, default=.8,
                        help='in-place rotation floor in rad/s (0.2..1.0)')
    parser.add_argument('--route', required=True,
                        help='route JSON under runtime/navigation/g1_nav2/routes')
    parser.add_argument('--return-point', default=None,
                        help='optional extra return point; omitted = finish at last route point')
    parser.add_argument('--start-index', type=int, default=0,
                        help='zero-based first point index for a partial tour')
    parser.add_argument('--auto-continue', action='store_true',
                        help='test only: advance 2.5s after arrival without a next command')
    parser.add_argument('--relocalize', choices=['off', 'report', 'apply'], default='apply',
                        help='station/stall scan-match relocalization; report only logs')
    parser.add_argument('--goal-fallback', choices=['nearest', 'off'], default='nearest',
                        help='when a leg goal is inflated/planless, walk to the nearest '
                             'reachable stand instead of aborting')
    parser.add_argument('--prealign', choices=['off'], default='off',
                        help='05 keeps facing visitors while waiting; next-leg prealignment is disabled')
    parser.add_argument('--arrive-radius', type=float, default=.85,
                        help='positional arrival radius in metres (tour09: 0.85, '
                             'cancel mid-braking before the gait-floor crawl)')
    parser.add_argument('--arrive-hold', type=float, default=.3,
                        help='seconds within the radius before the goal is canceled')
    parser.add_argument('--crowd', choices=['off', 'report', 'apply'], default='apply',
                        help='estimate the visitors\' bearing on arrival and face them; '
                             'report only logs the estimate')
    parser.add_argument('--crowd-fallback', choices=['audience', 'off'], default='audience',
                        help='use the separate audience_yaw when the approach result is unavailable; '
                             'off explicitly disables the default audience direction')
    parser.add_argument('--crowd-timeout', type=float, default=8.,
                        help='seconds to wait for the crowd estimate')
    parser.add_argument('--crowd-recheck', type=float, default=2.,
                        help='seconds of stationary scan window collected while the '
                             'arrival turn is already running, to refine a '
                             'low-confidence prefetch')
    parser.add_argument('--retry-window', type=float, default=120.,
                        help='seconds to keep retrying a blocked leg start '
                             'before giving up (0 disables the retry)')
    parser.add_argument('--retry-interval', type=float, default=3.,
                        help='seconds between leg-start retry attempts')
    parser.add_argument('--leg-restarts', type=int, default=5,
                        help='mid-leg restart rounds after a 40/45 s block '
                             '(0 = old behaviour: abort)')
    parser.add_argument('--max-tour-seconds', type=float, default=1800.)
    parser.add_argument('--handoff-file', help='Run-scoped bridge-silence receipt for early task handoff')
    args = parser.parse_args()
    if not .2 <= args.turn_floor <= 1.0:
        parser.error('--turn-floor must be within 0.2..1.0')
    if not 600. <= args.max_tour_seconds <= 7200.:
        parser.error('--max-tour-seconds must be within 600..7200')
    if not .2 <= args.arrive_radius <= 1.2:
        parser.error('--arrive-radius must be within 0.2..1.2')
    if not .3 <= args.arrive_hold <= 3.:
        parser.error('--arrive-hold must be within 0.3..3.0')
    if not 4. <= args.crowd_timeout <= 20.:
        parser.error('--crowd-timeout must be within 4..20')
    if not 1. <= args.crowd_recheck <= 3.:
        parser.error('--crowd-recheck must be within 1..3')
    if not 0. <= args.retry_window <= 600.:
        parser.error('--retry-window must be within 0..600')
    if not .5 <= args.retry_interval <= 30.:
        parser.error('--retry-interval must be within 0.5..30')
    if not 0 <= args.leg_restarts <= 20:
        parser.error('--leg-restarts must be within 0..20')
    root = Path(__file__).resolve().parents[1]
    route_path = Path(args.route).resolve()
    route_path.relative_to((root/'routes').resolve())
    points = json.loads(route_path.read_text())['points']
    if not 0 <= args.start_index < len(points):
        parser.error('--start-index outside the route')
    return_path = None
    if args.return_point:
        return_path = Path(args.return_point).resolve()
        return_path.relative_to((root/'routes').resolve())
        if not return_path.is_file():
            parser.error('--return-point must name an existing JSON file')
    if args.nav2_arrival:
        args.crowd = 'off'
    if args.crowd == 'apply' and args.crowd_fallback == 'audience':
        checked = list(points[args.start_index:])
        if return_path is not None:
            recorded = json.loads(return_path.read_text())
            checked.append(dict(id='return', audience_yaw=recorded.get('audience_yaw')))
        try:
            validate_audience_points(checked)
        except ValueError as exc:
            parser.error(str(exc))
    if args.check_route:
        print(json.dumps(dict(valid=True, route=str(route_path),
                              points=[point['id'] for point in points[args.start_index:]],
                              crowd_fallback=args.crowd_fallback)))
        return
    if args.turn_only_degrees is not None:
        if not math.isfinite(args.turn_only_degrees) or not 10<=abs(args.turn_only_degrees)<=170:
            parser.error('turn-only angle must be 10..170 degrees in either direction')
        if not math.isfinite(args.turn_timeout) or not 5<=args.turn_timeout<=60:
            parser.error('turn timeout must be 5..60 seconds')
    if args.auto_continue or args.start_index or args.return_point:
        parser.error('Integrated runner requires all stations and explicit narration release')
    import re
    if not args.run_tag or not re.fullmatch('[a-f0-9]{32}', args.run_tag):
        parser.error('--run-tag must be a session UUID hex')
    tag = args.run_tag
    sock = root/'runtime'/('t'+str(os.getpid())+'.sock')
    enable = str(sock)+'.enable'
    status = root/'logs'/'tour_status.json'
    command = root/'logs'/'tour_command.json'
    logfile = root/'logs'/('tour_bridge_'+tag+'.jsonl')
    if os.path.exists(command):
        os.unlink(command)
    # Reuse the resident action clients and server acknowledgement; no new
    # DDS process or unconditional two-second status sleep on each side.
    sys.path.insert(0,str(root.parents[2]))
    from GuideBot.navigation.runtime_client import NavigationRuntime
    retained_runtime=NavigationRuntime()
    retained_runtime.call('cancel_goals')
    if args.bootstrap_file:
        from departure_gate import write_bootstrap
        write_bootstrap(args.bootstrap_file,tag)
    # turn4 is turn3 with --turn-floor allowed up to 1.0; it needs the .8 forward
    # envelope of the 06/07 stacks. turn2 stays capped at .5.
    if args.turn_floor > .6:
        if args.max_forward <= .5:
            parser.error('--turn-floor above 0.6 needs the 07 stack '
                         '(--max-forward .8)')
        bridge_script = 'host_velocity_bridge_turn4.py'
    elif args.max_forward > .5:
        bridge_script = 'host_velocity_bridge_turn3.py'
    else:
        bridge_script = 'host_velocity_bridge_turn2.py'
    bridge_command = [sys.executable, str(root/'scripts'/bridge_script),
        '--socket', str(sock), '--enable-file', enable,
        '--duration', str(int(args.max_tour_seconds+120)),
        '--max-forward', str(args.max_forward), '--turn-floor', str(args.turn_floor)]
    if args.handoff_file and bridge_script == 'host_velocity_bridge_turn4.py':
        bridge_command += ['--handoff-file', args.handoff_file,
                           '--mission-status', str(status), '--run-tag', tag]
    if args.snap_forward_cap:
        bridge_command += ['--snap-forward-cap']
    env = dict(os.environ)
    if args.prepare_file or args.turn_only_degrees is not None:
        if bridge_script != 'host_velocity_bridge_turn4.py':
            parser.error('Prepared departure requires turn4 passive discovery bridge')
        bridge_command += ['--defer-control']
    if args.live:
        bridge_command += ['--live', '--expected-fsm', str(args.expected_fsm)]
    else:
        env.update(ROS_DOMAIN_ID='43', ROS_LOCALHOST_ONLY='0', CYCLONEDDS_URI=
            '<CycloneDDS><Domain><General><Interfaces><NetworkInterface name="lo" multicast="false" />'
            '</Interfaces><AllowMulticast>false</AllowMulticast></General></Domain></CycloneDDS>')
    worker_process = None
    enabled = False
    stop_requested = False

    def stop(_signum, _frame):
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    with logfile.open('w') as stream:
        bridge = subprocess.Popen(bridge_command, env=env, stdout=stream, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic()+4
            while not sock.exists() and bridge.poll() is None and time.monotonic()<deadline:
                time.sleep(.05)
            if not sock.exists():
                raise RuntimeError('bridge did not start')
            worker_env = (['-e', 'GUIDEBOT_PREPARE_FILE=/work/runtime/'+Path(args.prepare_file).name] if args.prepare_file else [])
            if args.nav2_arrival:
                worker_env += ['-e', 'GUIDEBOT_NAV2_ARRIVAL=1']
            if args.turn_only_degrees is not None:
                worker_env += ['-e','GUIDEBOT_TURN_TEST_RUN='+tag,
                               '-e','GUIDEBOT_TURN_DEGREES='+str(args.turn_only_degrees),
                               '-e','GUIDEBOT_TURN_HEALTH_MODE='+args.turn_health_mode,
                               '-e','GUIDEBOT_TURN_TIMEOUT='+str(args.turn_timeout)]
            worker_process = subprocess.Popen(['docker', 'exec']+worker_env+['guidebot-nav-guard', '/bin/bash', '-c',
                'source /opt/ros/humble/setup.bash; python3 /work/scripts/tour_integrated_05.py '
                '--worker "${1}" "${2}" "${3}" "${4}" "${5}" "${6}" "${7}" "${8}" "${9}" "${10}" '
                '"${11}" "${12}" "${13}" "${14}" "${15}" "${16}" "${17}" "${18}" "${19}" '
                '"${20}" "${21}" "${22}" "${23}"', 'bash',
                '/work/runtime/'+sock.name, '/work/runtime/'+Path(enable).name,
                '/work/logs/'+status.name, '/work/logs/'+command.name,
                '0' if args.live else '1', '/work/routes/'+str(route_path.relative_to((root/'routes').resolve())),
                str(args.max_forward), str(args.start_index), tag,
                '1' if args.auto_continue else '0',
                '/work/routes/'+str(return_path.relative_to((root/'routes').resolve())) if return_path is not None else '',
                args.relocalize, args.goal_fallback, args.prealign,
                str(args.arrive_radius), str(args.arrive_hold),
                args.crowd, args.crowd_fallback, str(args.crowd_timeout),
                str(args.retry_window), str(args.retry_interval),
                str(args.leg_restarts), str(args.crowd_recheck)])
            deadline = time.monotonic()+args.max_tour_seconds+60
            while worker_process.poll() is None and time.monotonic()<deadline and not stop_requested:
                mission = json.loads(status.read_text()) if status.exists() else {}
                state_path = Path(enable+'.state.json')
                state = json.loads(state_path.read_text()) if state_path.exists() else {}
                if state.get('fault') or bridge.poll() is not None:
                    raise RuntimeError('bridge fault or exit: '+str(state.get('fault')))
                if mission.get('stage') in ('finishing', 'done'):
                    if os.path.exists(enable):
                        os.unlink(enable)
                elif (not enabled and mission.get('run') == tag and mission.get('stage') == 'ready_for_enable'
                        and state.get('health_ready')
                        and (not args.live or state.get('fsm') == args.expected_fsm)):
                    set_enabled(enable, state)
                    enabled = True
                time.sleep(.05)
            if worker_process.poll() is None:
                raise RuntimeError('operator stop or tour timeout')
        finally:
            # Disarm first; the worker exits on its own and its final zero
            # still reaches the live bridge (docker exec signal forwarding is
            # not reliable, so do not rely on SIGTERM reaching the container).
            if os.path.exists(enable):
                os.unlink(enable)
            if worker_process is not None and worker_process.poll() is None:
                deadline = time.monotonic()+8
                while worker_process.poll() is None and time.monotonic() < deadline:
                    time.sleep(.05)
                if worker_process.poll() is None:
                    worker_process.terminate()
                    worker_process.wait(timeout=5)
            try:
                # If a worker crashed before its finally block, clear only the
                # speed limit owned by this run. The bridge is disarmed first.
                cleanup_state=json.loads(status.read_text()) if status.exists() else {}
                reset_needed=(cleanup_state.get('run')==tag and cleanup_state.get('speed_limit05_active') is True)
                reset=subprocess.run(['docker','exec','guidebot-nav-guard','/bin/bash','-c',
                    'source /opt/ros/humble/setup.bash; exec python3 /work/scripts/speed_limit05.py "$1" "$2" "$3" "$4" "$5"',
                    'bash','--reset','--status','/work/logs/tour_status.json','--run-tag',tag],timeout=5) if reset_needed else None
                if reset is not None and reset.returncode:
                    print('05 speed-limit cleanup failed; inspect navigation.log',flush=True)
            except (OSError,ValueError,subprocess.TimeoutExpired):
                print('05 speed-limit cleanup unavailable; inspect navigation.log',flush=True)
            bridge.terminate()
            bridge.wait(timeout=5)
            # Worker done already canceled its goal. Never issue a late global
            # cancel after handing control to a stationary business task.
            handed_off = False
            if args.handoff_file:
                try:
                    receipt = json.loads(Path(args.handoff_file).read_text())
                    handed_off = receipt.get('run') == tag and receipt.get('quiesced') is True
                except (OSError, ValueError):
                    pass
            if not handed_off:retained_runtime.call('cancel_goals')
    mission = json.loads(status.read_text()) if status.exists() else {}
    events = [json.loads(line) for line in logfile.read_text().splitlines() if line.startswith('{')]
    outputs = [event for event in events if 'velocity' in event]
    result = dict(live=args.live, enabled=enabled, mission=mission,
        final_output_zero=bool(outputs and outputs[-1]['velocity'] == [0., 0., 0.]),
        stopped=bool(events and events[-1].get('stopped')), bridge_log=str(logfile))
    print(json.dumps(result), flush=True)
    if (mission.get('error') or not enabled or not result['final_output_zero'] or not result['stopped']
            or worker_process is None or worker_process.returncode != 0):
        raise SystemExit(2)


if __name__ == '__main__':
    if len(sys.argv) == 25 and sys.argv[1] == '--worker':
        worker(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[6] == '1',
               sys.argv[7], float(sys.argv[8]), int(sys.argv[9]), sys.argv[10],
               sys.argv[11] == '1', sys.argv[12], sys.argv[13], sys.argv[14],
               sys.argv[15], float(sys.argv[16]), float(sys.argv[17]),
               sys.argv[18], sys.argv[19], float(sys.argv[20]),
               float(sys.argv[21]), float(sys.argv[22]), int(sys.argv[23]),
               float(sys.argv[24]))
    else:
        main()

"""Configure map-frame audience headings without changing navigation poses or moving the robot."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid

from tour_policy05 import finite_angle, validate_audience_points


def clone_route(source, destination):
    route = json.loads(Path(source).read_text())
    route['audience_route_version'] = 5
    for point in route['points']:
        point.setdefault('audience_yaw', None)
    with Path(destination).open('x') as stream:
        json.dump(route, stream, ensure_ascii=False, indent=2)
        stream.write('\n')


def set_heading(path, point_id, angle, source):
    if not finite_angle(angle):
        raise ValueError('audience angle must be finite radians within [-pi, pi]')
    path = Path(path)
    route = json.loads(path.read_text())
    if route.get('audience_route_version') != 5:
        raise ValueError('use a separate version05 route; clone the original route first')
    matches = [point for point in route['points'] if point['id'] == point_id]
    if len(matches) != 1:
        raise ValueError('point id must exist exactly once: '+point_id)
    matches[0].update(audience_yaw=float(angle), audience_yaw_source=source,
                      audience_yaw_updated=time.time())
    backup = path.with_name(path.name+'.before_audience_'+str(time.time_ns()))
    shutil.copy2(path, backup)
    temporary = path.with_name(path.name+'.audience_'+str(os.getpid())+'.tmp')
    try:
        temporary.write_text(json.dumps(route, ensure_ascii=False, indent=2)+'\n')
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return backup


def capture_pose():
    program = '''import json, math, time
import rclpy
from rclpy.time import Time
import tf2_ros
rclpy.init()
node = rclpy.create_node('guidebot_audience_yaw_readonly')
buffer = tf2_ros.Buffer()
listener = tf2_ros.TransformListener(buffer, node)
result = None
try:
    deadline = time.monotonic()+6.
    while time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=.05)
        try:
            transform = buffer.lookup_transform('map', 'base_link', Time())
            stamp = transform.header.stamp.sec+transform.header.stamp.nanosec*1e-9
            age = node.get_clock().now().nanoseconds/1e9-stamp
            if not -.5 <= age <= .5:
                continue
            position, rotation = transform.transform.translation, transform.transform.rotation
            angle = math.atan2(2*(rotation.w*rotation.z+rotation.x*rotation.y),
                               1-2*(rotation.y**2+rotation.z**2))
            result = dict(x=position.x, y=position.y, yaw=angle)
            break
        except Exception:
            continue
    if result is None:
        raise RuntimeError('fresh map -> base_link transform unavailable')
    print(json.dumps(result))
finally:
    node.destroy_node()
    rclpy.shutdown()
'''
    completed = subprocess.run(['docker', 'exec', 'guidebot-nav-guard', '/ros_entrypoint.sh',
                                'python3', '-c', program], check=True, capture_output=True,
                               text=True, timeout=10.)
    return json.loads(completed.stdout.strip().splitlines()[-1])


def goal_heading(route, point_id, frame, position, quaternion):
    if frame != 'map':
        raise ValueError('draw the audience arrow in the map frame')
    values = list(position)+list(quaternion)
    if len(position) != 2 or len(quaternion) != 4 or not all(
            isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) for value in values):
        raise ValueError('goal pose must contain finite position and quaternion values')
    point = next((point for point in route['points'] if point['id'] == point_id), None)
    if point is None:
        raise ValueError('unknown station: '+point_id)
    if math.hypot(position[0]-point['x'], position[1]-point['y']) > 1.2:
        raise ValueError('start the arrow near the highlighted station '+point_id)
    x, y, z, w = quaternion
    if not .9 <= x*x+y*y+z*z+w*w <= 1.1 or abs(x) > .01 or abs(y) > .01:
        raise ValueError('draw a planar direction arrow with a normalized quaternion')
    return math.atan2(2*(w*z+x*y), 1-2*(y*y+z*z))


def record_from_rviz(path, point_id=None):
    path = Path(path).resolve()
    runtime = Path(__file__).resolve().parents[1]
    relative = path.relative_to((runtime/'routes').resolve())
    route = json.loads(path.read_text())
    if route.get('audience_route_version') != 5:
        raise ValueError('use the separate version05 route')
    if point_id is not None:
        if not any(point['id'] == point_id for point in route['points']):
            raise ValueError('unknown station: '+point_id)
        selected = [point_id]
    else:
        selected = [point['id'] for point in route['points'] if not finite_angle(point.get('audience_yaw'))]
        if not selected:
            selected = [point['id'] for point in route['points']]
    for selected_id in selected:
        token = uuid.uuid4().hex
        cancel = runtime/'logs'/('audience_rviz_'+token+'.cancel')
        print('RViz: draw the direction arrow near '+selected_id+' in the dedicated audience window.', flush=True)
        command = ['docker', 'exec', 'guidebot-nav-guard', '/ros_entrypoint.sh',
                   'python3', '/work/scripts/audience_rviz05.py', '--route', '/work/routes/'+str(relative),
                   '--point', selected_id, '--cancel', '/work/logs/'+cancel.name]
        child = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
        recorded = None
        try:
            for line in child.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    print(line.rstrip(), flush=True)
                    continue
                if event.get('event') == 'selection':
                    recorded = event
                elif event.get('message'):
                    print(event['message'], flush=True)
            if child.wait() != 0 or recorded is None:
                raise ValueError('RViz selection ended before '+selected_id+' was recorded')
            route = json.loads(path.read_text())
            angle = goal_heading(route, selected_id, recorded['frame'], recorded['position'], recorded['quaternion'])
            backup = set_heading(path, selected_id, angle, 'rviz_audience_arrow')
            print(selected_id+' saved: '+str(round(math.degrees(angle), 2))+' degrees; backup '+str(backup), flush=True)
        finally:
            cancel.touch()
            try:
                child.wait(timeout=3.)
            except subprocess.TimeoutExpired:
                child.terminate()
                child.wait(timeout=2.)
            if child.stdout is not None:
                child.stdout.close()
            cancel.unlink(missing_ok=True)
    print('RViz audience recording complete', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['clone', 'set', 'capture', 'rviz', 'list', 'validate'])
    parser.add_argument('point', nargs='?')
    parser.add_argument('--route', required=True)
    parser.add_argument('--source')
    units = parser.add_mutually_exclusive_group()
    units.add_argument('--degrees', type=float)
    units.add_argument('--radians', type=float)
    args = parser.parse_args()
    try:
        if args.command == 'clone':
            if not args.source:
                parser.error('clone needs --source')
            clone_route(args.source, args.route)
            print('created separate audience route: '+args.route)
            return
        route = json.loads(Path(args.route).read_text())
        if args.command == 'rviz':
            record_from_rviz(args.route, args.point)
            return
        if args.command == 'list':
            for point in route['points']:
                angle = point.get('audience_yaw')
                print(point['id']+': '+(str(round(math.degrees(angle), 2))+' degrees'
                      if finite_angle(angle) else 'NOT CONFIGURED'))
            return
        if args.command == 'validate':
            validate_audience_points(route['points'])
            print('all audience headings configured')
            return
        if not args.point:
            parser.error('set/capture needs a point id')
        if args.command == 'capture':
            pose = capture_pose()
            point = next(point for point in route['points'] if point['id'] == args.point)
            if math.hypot(pose['x']-point['x'], pose['y']-point['y']) > 1.2:
                raise ValueError('robot is not within 1.2m of this station; confirm location first')
            angle, source = pose['yaw'], 'map_tf'
        else:
            if args.degrees is None and args.radians is None:
                parser.error('set needs --degrees or --radians')
            angle = math.radians(args.degrees) if args.degrees is not None else args.radians
            if not math.isfinite(angle):
                raise ValueError('angle must be finite')
            angle = math.atan2(math.sin(angle), math.cos(angle))
            source = 'explicit_angle'
        backup = set_heading(args.route, args.point, angle, source)
        print(json.dumps(dict(point=args.point, audience_yaw=angle, backup=str(backup))))
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError) as exc:
        parser.exit(1, str(exc)+'\n')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Offline route editing. No ROS imports, navigation goals or motion output."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3] / 'runtime/navigation/g1_nav2'


def route_path(value):
    path = Path(value).resolve()
    path.relative_to((ROOT / 'routes').resolve())
    if path.suffix != '.json':
        raise ValueError('路线文件必须是 developer/config/navigation/routes/ 下的 .json')
    return path


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.'+path.name, dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def read_route(path):
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or not isinstance(data.get('points'), list):
        raise ValueError('无效路线格式')
    ids = []
    for point in data['points']:
        if not isinstance(point, dict) or not isinstance(point.get('id'), str):
            raise ValueError('点位缺少字符串 id')
        ids.append(point['id'])
        if not all(type(point.get(k)) in (int, float) and math.isfinite(point[k])
                   for k in ('x', 'y', 'yaw')):
            raise ValueError('点位坐标/yaw必须为有限数字')
    if len(ids) != len(set(ids)):
        raise ValueError('路线有重复点名')
    return data


def selected_point(name, goal, now):
    if not isinstance(goal, dict) or goal.get('frame') != 'map':
        raise ValueError('目标坐标系必须为 map')
    stamp = goal.get('receipt')
    if type(stamp) not in (int, float) or not 0 <= now-stamp <= 120:
        raise ValueError('目标记录过期，请重选并确认生成新路径')
    xy, q = goal.get('position'), goal.get('orientation')
    if not isinstance(xy, list) or len(xy) != 2 or not isinstance(q, list) or len(q) != 4:
        raise ValueError('目标位置/四元数格式错误')
    if not all(type(v) in (int, float) and math.isfinite(v) for v in xy+q):
        raise ValueError('目标含无效数字')
    if not .9 < sum(v*v for v in q) < 1.1:
        raise ValueError('目标四元数未归一化')
    qx, qy, qz, qw = q
    return dict(id=name, x=xy[0], y=xy[1],
                yaw=math.atan2(2*(qw*qz+qx*qy), 1-2*(qy*qy+qz*qz)),
                q=q, receipt=stamp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='action', required=True)
    for action in ('new', 'record', 'list', 'delete', 'order'):
        sub = subs.add_parser(action)
        sub.add_argument('--route', required=True, help='developer/config/navigation/routes/ 下的路线JSON')
        if action == 'new':
            sub.add_argument('--map', required=True, help='maps/ 下已保存的地图名，不含扩展名')
        elif action in ('record', 'delete'):
            sub.add_argument('point', help='停止点名称，例如 p1')
        elif action == 'order':
            sub.add_argument('points', nargs='+', help='按新顺序列出全部点名')
        if action == 'record':
            sub.add_argument('--use-goal-as-audience', action='store_true',
                             help='将本次目标箭头朝向同时保存为预设观众朝向')
    args = parser.parse_args()
    try:
        path = route_path(args.route)
        if args.action == 'new':
            if not re.fullmatch(r'[A-Za-z0-9_-]+', args.map):
                raise ValueError('无效地图名')
            map_file = ROOT/'maps'/(args.map+'.yaml')
            if not map_file.is_file():
                raise ValueError('地图不存在，请先保存地图')
            data = dict(map=args.map,
                        map_yaml_sha256=hashlib.sha256(map_file.read_bytes()).hexdigest(), points=[])
            # Exclusive creation: never truncate an existing route.
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('x') as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write('\n')
        else:
            data = read_route(path)
            if args.action == 'record':
                goal = json.loads((ROOT/'logs/selected_goal.json').read_text())
                point = selected_point(args.point, goal, time.time())
                if args.use_goal_as_audience:
                    point.update(audience_yaw=point['yaw'],
                                 audience_yaw_source='rviz_goal_arrow',
                                 audience_yaw_updated=time.time())
                    data['audience_route_version'] = 5
                matches = [i for i,p in enumerate(data['points']) if p['id'] == args.point]
                if matches:
                    data['points'][matches[0]] = point
                else:
                    data['points'].append(point)
                write_json(path, data)
            elif args.action == 'delete':
                if args.point not in [p['id'] for p in data['points']]:
                    raise ValueError('点名不存在')
                data['points'] = [p for p in data['points'] if p['id'] != args.point]
                write_json(path, data)
            elif args.action == 'order':
                by_id = {p['id']: p for p in data['points']}
                if len(args.points) != len(by_id) or set(args.points) != set(by_id):
                    raise ValueError('重排必须把现有全部点名各列出一次')
                data['points'] = [by_id[name] for name in args.points]
                write_json(path, data)
        print(json.dumps(dict(route=str(path), map=data.get('map'),
                              count=len(data['points']),
                              terminal=data['points'][-1]['id'] if data['points'] else None,
                              points=data['points']), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, '路线操作失败：'+str(exc)+'\n')


if __name__ == '__main__':
    main()

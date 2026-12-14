#!/usr/bin/env python3
"""单点精度对位：以 Nav2 末段对位（0.15 m / 0.2 rad）停在录点并打印实测误差。

先按日常流程手动启动定位栈，在 RViz 确认初始位置；本工具只发送一个导航目标，
不做建图、录点或改图操作。到达后打印 DOCK_RESULT 一行，便于多次实跑比较落点。
"""
import argparse
import json
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from GuideBot.navigation.assets import LABELS, active_map, load_navigation, read_points
from GuideBot.navigation.navigator import Navigator
from GuideBot.navigation.stack import wait_navigation_ready
from tools.navigation.common import NAV, STATE, ensure_navigation, tool_lock


def last_json(path):
    try:
        rows = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    except (OSError, ValueError):
        return {}
    return rows[-1] if rows else {}


def result_line(point, row):
    return 'DOCK_RESULT point={} distance_m={} yaw_error_rad={} verified={}'.format(
        point, row.get('distance_m'), row.get('yaw_error_rad'), row.get('arrival_position_verified'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--point', choices=list(LABELS), default='point3')
    parser.add_argument('--check', action='store_true', help='只检查地图与点位文件')
    args = parser.parse_args()

    identity = active_map()
    points = read_points(identity)
    if args.point not in points:
        raise RuntimeError('点位未录入：' + args.point)
    pose = points[args.point]
    print('地图 {}；{}（{}） x={:.3f} y={:.3f} yaw={:.3f}'.format(
        identity['map_id'], args.point, LABELS[args.point], pose['x'], pose['y'], pose['yaw']), flush=True)
    if args.check:
        return 0

    with tool_lock():
        config = load_navigation()
        ensure_navigation(identity['map_id'])
        stopping = threading.Event()
        wait_navigation_ready(stopping)
        if input('（Enter）授权前往 {} 精度对位；q 退出：'.format(args.point)).strip().lower() == 'q':
            return 0
        root = Path(tempfile.mkdtemp(prefix='dock-', dir=str(STATE)))
        print('本轮日志：' + str(root), flush=True)
        navigator = Navigator(config, root, stopping, point_ids=[args.point], nav2_arrival=True)
        error = None
        try:
            navigator.navigate(args.point)
        except Exception as failure:
            error = str(failure)
        finally:
            stopping.set()
            navigator.close()
        row = last_json(root / 'arrivals.jsonl') or last_json(NAV / 'logs/tour_status.json')
        print(result_line(args.point, row), flush=True)
        if error is not None:
            print('精度对位失败：' + error, file=sys.stderr, flush=True)
            return 1
        distance = row.get('distance_m')
        yaw_error = row.get('yaw_error_rad')
        if distance is None or abs(distance) > 0.15:
            print('位置误差超出 0.15 m 验收线', file=sys.stderr, flush=True)
            return 1
        if yaw_error is not None and abs(yaw_error) > 0.2:
            print('朝向误差超出 0.2 rad 验收线', file=sys.stderr, flush=True)
            return 1
        return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, EOFError):
        print('\n精度对位已停止。')
        raise SystemExit(1)
    except Exception as error:
        print('精度对位失败：' + str(error), file=sys.stderr)
        raise SystemExit(1)

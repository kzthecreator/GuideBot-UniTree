#!/usr/bin/env python3
"""录点自动清图看门狗 (2026-11-30 新文件, 只读不改地图/路线, 不发任何运动).

RViz 每成功规划一次, 容器里的 capture_preview_goal.py 就会原子更新
logs/selected_goal.json. 本脚本监视该文件, 一有新的点被规划出来就调用
global/local 两个 clear_entirely 服务, 然后等静态层重建, 保证下一次点目标
时代价地图是"只有静态图 + 当前激光"的干净状态.

在宿主机运行 (调用 docker exec), 只依赖标准库. 用法:

    cd ~/GuideBot/nav2_work
    python3 scripts/clear_on_capture.py

    # 只清一次后退出
    python3 scripts/clear_on_capture.py --once

    # 换用其它容器 / 目标文件
    python3 scripts/clear_on_capture.py --container guidebot-nav-guard \
        --goal logs/selected_goal.json

注意: 只在录点会话中使用; 导览运行中不要清图. 清图不是修复定位漂移,
只是把旧标记 (含定位偏差产生的错位障碍) 从规划层清掉.
"""
import argparse
import os
import subprocess
import sys
import time

CLEAR = (
    'source /opt/ros/humble/setup.bash; '
    'ros2 service call /global_costmap/clear_entirely_global_costmap '
    'nav2_msgs/srv/ClearEntireCostmap "{}" >/dev/null; '
    'ros2 service call /local_costmap/clear_entirely_local_costmap '
    'nav2_msgs/srv/ClearEntireCostmap "{}" >/dev/null; '
    'exit 0'
)


def clear(container, timeout):
    try:
        done = subprocess.run(
            ['docker', 'exec', container, '/bin/bash', '-c', CLEAR],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=timeout, text=True)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return False, str(exc)
    if done.returncode != 0:
        return False, (done.stderr or '').strip()[:200]
    return True, ''


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--goal', default=os.path.join(os.path.dirname(os.path.realpath(__file__)), '../../../runtime/navigation/g1_nav2/logs/selected_goal.json'),
                    help='录点工具写出的目标文件 (相对 nav2_work 或绝对路径)')
    ap.add_argument('--container', default='guidebot-nav-guard')
    ap.add_argument('--settle', type=float, default=1.5,
                    help='清图后等待静态层重建的秒数 (默认 1.5)')
    ap.add_argument('--once', action='store_true', help='只清一次后退出')
    ap.add_argument('--no-initial', action='store_true',
                    help='启动时不清图, 只等新的录点')
    args = ap.parse_args()
    goal = os.path.abspath(args.goal)
    if not os.path.isdir(os.path.dirname(goal)):
        ap.error('目录不存在: ' + os.path.dirname(goal))

    def run_once(tag):
        ok, message = clear(args.container, timeout=max(10., args.settle + 8.))
        now = time.strftime('%H:%M:%S')
        if ok:
            print('[%s] %s: 已清理 global/local 代价地图' % (now, tag), flush=True)
            if args.settle > 0:
                time.sleep(args.settle)
            return True
        print('[%s] %s: 清理失败 (%s)' % (now, tag, message), file=sys.stderr, flush=True)
        return False

    if not args.no_initial:
        run_once('启动')
    if args.once:
        return 0

    last = None
    missing = None
    print('监视 %s, 每出现一个新规划就清理一次 (Ctrl-C 退出)' % goal, flush=True)
    try:
        while True:
            try:
                stamp = os.stat(goal).st_mtime_ns
            except FileNotFoundError:
                if missing is None:
                    missing = time.time()
                    print('等待录点文件出现: %s' % goal, file=sys.stderr, flush=True)
                stamp = None
            else:
                missing = None
            if stamp is not None and stamp != last:
                if last is not None:
                    run_once('新点')
                last = stamp
            time.sleep(.5)
    except KeyboardInterrupt:
        print('退出', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""每按一次Enter前往下一个点；默认第一站point0。"""
import argparse
from pathlib import Path
import sys
import tempfile
import threading
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from GuideBot.navigation.assets import LABELS, active_map, load_navigation, read_points
from GuideBot.navigation.navigator import Navigator
from tools.navigation.common import ensure_navigation, STATE, tool_lock


def walk(navigator, points, prompt=input):
    for name in points:
        while True:
            answer=prompt('（Enter）前往{}（{}）；q退出：'.format(name,LABELS[name])).strip()
            if answer.lower()=='q':return
            if not answer:break
        print('正在前往 '+name+'；到达前不会接受下一站指令。',flush=True)
        navigator.navigate(name)
        print('已到达 '+name+'（'+LABELS[name]+'）。',flush=True)
    print('逐点测试完成。')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--already-at-point0',action='store_true',
        help='确认已经在point0时跳过point0，首次Enter前往point1')
    parser.add_argument('--nav2-arrival', action='store_true', help='启用 Nav2 与录点末段对位')
    args=parser.parse_args()
    with tool_lock():
        identity=active_map();points=read_points(identity)
        missing=set(LABELS)-set(points)
        if missing:raise ValueError('请先录完全部点位：'+', '.join(sorted(missing)))
        order=list(LABELS)[1:] if args.already_at_point0 else list(LABELS)
        config=load_navigation();ensure_navigation(identity['map_id'])
        print('Enter只触发一次前往下一点，不会自动连续行走。')
        print('如RViz定位不对，请先q退出、修正2D Pose Estimate，再重新运行。')
        if args.already_at_point0:
            print('已确认在point0；首次Enter前往point1。')
        else:
            print('首次Enter前往point0，随后依次前往point1、point2、point3。')
        stopping=threading.Event()
        root=Path(tempfile.mkdtemp(prefix='route-',dir=str(STATE)))
        navigator=Navigator(config,root,stopping,point_ids=order, nav2_arrival=args.nav2_arrival)
        print('本轮日志：'+str(root))
        try:walk(navigator,order)
        finally:
            stopping.set();navigator.close()
    return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except (KeyboardInterrupt,EOFError):print('\n逐点测试已停止。')
    except Exception as error:print('导航测试失败：'+str(error),file=sys.stderr);raise SystemExit(1)

#!/usr/bin/env python3
"""按Enter录制四个点；--point 2仅覆盖指定点，不保存点位历史。"""
import argparse
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from GuideBot.navigation.assets import LABELS, active_map, read_points, save_point
from tools.navigation.common import ensure_navigation, read_pose, rviz_command, tool_lock


def collect(identity, selected, capture=read_pose, prompt=input, path=None):
    from GuideBot.navigation.assets import ASSETS
    path=path or ASSETS/'points.json'
    if selected:read_points(identity,path)  # Reject partial edits against a different map.
    for index,name in enumerate([selected] if selected else LABELS):
        while True:
            answer=prompt('（Enter）录入{}（{}）：请先在RViz确认当前位置和朝向；q退出：'.format(name,LABELS[name])).strip()
            if answer.lower()=='q':return
            if answer:continue
            try:
                pose=capture()
                save_point(identity,name,pose,replace_all=not selected and index==0,path=path)
            except (ValueError,RuntimeError) as error:
                print('本次未写入：'+str(error)+'；修正后再按Enter。');continue
            print('已覆盖保存 {}：x={:.3f}, y={:.3f}, yaw={:.3f} rad'.format(name,pose['x'],pose['y'],pose['yaw']),flush=True)
            break


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--point',type=int,choices=range(4),help='只重新录制这个编号的点，保留其他点')
    args=parser.parse_args()
    with tool_lock():
        identity=active_map();ensure_navigation(identity['map_id'])
        print('如尚未打开RViz，请在NoMachine桌面终端运行：\n'+rviz_command())
        print('录制的是map坐标；讲解朝向与此处录入的朝向相同。正式任务自动读取本文件。')
        collect(identity,'point'+str(args.point) if args.point is not None else None)
    return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except (KeyboardInterrupt,EOFError):print('\n已结束；已经保存的点保留。')
    except Exception as error:print('录点失败：'+str(error),file=sys.stderr);raise SystemExit(1)

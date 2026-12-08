#!/usr/bin/env python3
"""Manually advance tourtest12 at each station; standard library only.

Run on the robot host, with tourtest12 already running WITHOUT --auto-continue.
This tool neither starts the tour nor publishes velocity. The first leg starts
according to the existing runner. Ctrl-C/EOF exits this tool, not the runner.
"""
import argparse
import json
import math
import os
from pathlib import Path
import select
import sys
import tempfile
import time


DEFAULT_STATE = (Path(__file__).resolve().parents[3] /
                 'runtime/navigation/g1_nav2/logs')


def read_status(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def station_key(state):
    return state.get('run'), state.get('index'), state.get('point')


def request_next(directory, expected, submitted, now=None):
    """Recheck state on Enter, then write the existing runner command schema."""
    now = time.time() if now is None else now
    state = read_status(directory/'tour_status.json')
    key = station_key(state)
    if not key[0] or key != expected:
        raise ValueError('会话或点位已变化，本次 Enter 不放行，请看最新状态。')
    stamp = state.get('updated')
    if (type(stamp) not in (int, float) or not math.isfinite(stamp)
            or not 0 <= now-stamp <= 15.):
        raise ValueError('导航状态过期，未发送；请先检查导航进程。')
    if state.get('auto_continue') is not False:
        raise ValueError('需使用未带 --auto-continue 的导航进程。')
    if state.get('stage') != 'arrived':
        raise ValueError('当前未到站，本次 Enter 不会排队或提前放行。')
    index, total = state.get('index'), state.get('total')
    if type(index) is not int or type(total) is not int or not 1 <= index < total:
        raise ValueError('没有下一站；最后一点由导航程序自行结束。')
    if key in submitted:
        raise ValueError('本站已发送放行请求，正在等待导航程序处理。')
    previous = read_status(directory/'tour_command.json')
    seq = (previous['seq']+1 if previous.get('run') == key[0]
           and type(previous.get('seq')) is int else 1)
    command = dict(run=key[0], seq=seq, command='next', written=now,
                   point=key[2], stage='arrived')
    fd, temporary = tempfile.mkstemp(prefix='.enter_next_', dir=str(directory))
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(command, stream)
        os.replace(temporary, str(directory/'tour_command.json'))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    submitted.add(key)
    return command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-dir', type=Path, default=DEFAULT_STATE,
                        help='导航状态目录；默认自动定位到本仓库的导航 logs')
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error('请在交互终端前台运行，不要用 nohup 或重定向输入。')
    directory = args.state_dir.resolve()
    submitted = set()
    active_run = None
    shown = None
    expected = None
    print('Enter：到站后放行下一站。首段由原导航程序启动。', flush=True)
    print('Ctrl-C 仅关闭此工具；停止导航请另运行 tour_ctl.py stop。', flush=True)
    try:
        while True:
            state = read_status(directory/'tour_status.json')
            key = station_key(state)
            stage = state.get('stage')
            signature = (key, stage)
            if signature != shown:
                shown = signature
                expected = key
                if key[0]:
                    if active_run is not None and active_run != key[0]:
                        print('导航已切换会话，请重新启动此工具。', flush=True)
                        return
                    active_run = key[0]
                    if state.get('auto_continue') is True:
                        print('当前导航开启了自动放行；请去掉 --auto-continue 后重启导航。', flush=True)
                        return
                    print('状态：{}，点位：{}（{}/{}）'.format(
                        stage, key[2], key[1], state.get('total')), flush=True)
                    if stage in ('done', 'finishing'):
                        print('导航结束：{}'.format(state.get('error') or state.get('reason') or stage), flush=True)
                        return
                    if stage == 'arrived':
                        print('按 Enter 请求下一站；到站转向仍由原程序处理。', flush=True)
                else:
                    print('等待导航状态；请先启动 tourtest12（不带 --auto-continue）。', flush=True)
            ready, _, _ = select.select([sys.stdin], [], [], .2)
            if not ready:
                continue
            line = sys.stdin.readline()
            if not line:
                return
            if line.strip():
                print('只需按 Enter，无需输入文字。', flush=True)
                continue
            try:
                command = request_next(directory, expected, submitted)
                print('已请求从 {} 前往下一站。'.format(command['point']), flush=True)
            except (ValueError, OSError) as exc:
                print(str(exc), flush=True)
    except KeyboardInterrupt:
        print('\n已关闭 Enter 工具；未向导航发送停止命令。', flush=True)


if __name__ == '__main__':
    main()

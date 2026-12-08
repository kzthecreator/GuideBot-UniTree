#!/usr/bin/env python3
"""Explicit operator control. Never publishes a robot request."""
import argparse
import json
import os
import tempfile
import time


def set_enabled(path, state):
    if state.get('stopped') or time.monotonic()-state['updated_monotonic'] > 2:
        raise ValueError('桥已退出或状态过期')
    os.kill(state['pid'], 0)
    if not state['health_ready'] or state['fault']:
        raise ValueError('雷达/里程计/定位/TF未就绪，或桥已锁停')
    if state['live'] and state['fsm'] != state['expected_fsm']:
        raise ValueError('机器人状态未确认')
    fd, temporary = tempfile.mkstemp(prefix='.bridge_enable_', dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(state['enable_token'])
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=['status', 'enable', 'disable'])
    ap.add_argument('--enable-file', required=True)
    args = ap.parse_args()
    if args.action == 'disable':
        try:
            os.unlink(args.enable_file)
        except FileNotFoundError:
            pass
        print('已撤销启用文件；运行中的桥应在下一周期归零。须核对机器人实际停止。')
        return
    with open(args.enable_file+'.state.json') as stream:
        state = json.load(stream)
    if args.action == 'status':
        print(json.dumps({k: v for k, v in state.items() if k != 'enable_token'}, ensure_ascii=False))
    else:
        set_enabled(args.enable_file, state)
        print('已请求启用；仍需启用后新指令、有效G1回执和持续健康数据。')


if __name__ == '__main__':
    main()

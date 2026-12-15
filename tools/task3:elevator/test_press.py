#!/usr/bin/env python3
"""从机器人当前位置启动 ELEPRESS2 独立按梯测试。"""
import argparse
from pathlib import Path
import signal
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from GuideBot.task.elevator.handoff import press_elevator, resolve_entry


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--elepress-root', type=Path, help='ELEPRESS2 部署目录')
    args = parser.parse_args(argv)
    if not sys.stdin.isatty():
        parser.error('请在现场交互终端运行')
    return press_elevator(resolve_entry(args.elepress_root), close_vision_on_exit=True,
                          start_message='从当前位置启动 ELEPRESS2。')


if __name__ == '__main__':
    def terminate(_signal, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, terminate)
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except (RuntimeError, OSError) as error:
        print('独立按梯失败 ' + str(error), file=sys.stderr)
        raise SystemExit(1)

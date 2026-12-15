#!/usr/bin/env python3
"""从 RViz 确认的当前位置导航到 Point 3，再交给 ELEPRESS2。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
import signal
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from GuideBot.navigation.assets import load_navigation
from GuideBot.navigation.lifecycle import StationaryStack, prepare_stationary_start
from GuideBot.navigation.navigator import Navigator, validate_waypoints
from GuideBot.navigation.stack import STATE, require_navigation, tool_lock
from GuideBot.task.elevator.handoff import ensure_vision, press_elevator, resolve_entry


def run_experiment(entry, config, directory):
    require_navigation(config['map_id'])
    initial = prepare_stationary_start(config, {})
    stopping = threading.Event()
    stack = StationaryStack(config, initial['checkpoint'], stopping=stopping)
    navigator = None
    try:
        navigator = Navigator(config, directory, stopping, task=3,
                              lifecycle=stack)
        navigator.navigate('point3')
        arrived_at = time.monotonic()
    except BaseException:
        stopping.set()
        if navigator is None:
            stack.close()
        else:
            navigator.close()
        raise

    def close_navigation():
        stopping.set()
        navigator.close()
        exited_at = time.monotonic()
        print(f'[ELEVATOR_TIMING] navigation_return={arrived_at:.6f} '
              f'navigation_closed={exited_at:.6f} cleanup_s={exited_at-arrived_at:.3f}', flush=True)

    with ExitStack() as vision_cleanup:
        with ThreadPoolExecutor(max_workers=1) as executor:
            navigation_closed = executor.submit(close_navigation)
            ensure_vision(entry, vision_cleanup)
            navigation_closed.result()
        return press_elevator(entry, close_vision_on_exit=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--elepress-root', type=Path,
                        help='包含 GuideBot_goal_press_11 等兄弟目录的 ELEPRESS2 根目录')
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error('请在现场交互终端运行')
    entry = resolve_entry(args.elepress_root)

    with tool_lock():
        config = load_navigation()
        validate_waypoints(config, task=3)
        directory = Path(tempfile.mkdtemp(prefix='elevator-handoff-', dir=str(STATE)))
        print('导航日志 ' + str(directory), flush=True)
        return run_experiment(entry, config, directory)


if __name__ == '__main__':
    def terminate(_signal, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, terminate)
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, EOFError):
        raise SystemExit(130)
    except (RuntimeError, OSError, ValueError) as error:
        print('电梯交接实验失败 ' + str(error), file=sys.stderr)
        raise SystemExit(1)

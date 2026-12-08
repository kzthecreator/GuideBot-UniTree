"""Read process identities before starting another graph; never stop processes."""
import os
from pathlib import Path


def conflicts(proc=Path('/proc'), uid=None):
    uid = os.getuid() if uid is None else uid
    found = []
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != uid:
                continue
            argv = (entry/'cmdline').read_bytes().decode(errors='replace').strip('\0').split('\0')
            ros = any(argv[i:i+2] == ['-m', 'runtime.ros2.nodes.runner'] for i in range(len(argv)-1))
            launcher = any(Path(a).name == 'main.py' for a in argv[1:]) and '--service' in argv
            native = bool(argv and Path(argv[0]).name == 'motion_library_server' and '--offline-server' not in argv)
            if ros or launcher or native:
                found.append(int(entry.name))
        except (OSError, ValueError):
            continue
    return sorted(found)


if __name__ == '__main__':
    pids = conflicts()
    if pids:
        print('已有GuideBot会话或上肢控制进程：PID '+', '.join(map(str, pids)))
        print('请先在旧会话终端按Ctrl+C正常退出，再运行02版。尚未启动新ROS或硬件。')
        raise SystemExit(2)

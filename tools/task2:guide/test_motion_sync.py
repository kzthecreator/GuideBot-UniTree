#!/usr/bin/env python3
"""整站试播 Task 2 正式讲稿和预录双臂动作。"""

import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('point', choices=('point1', 'point2'), help='point1 沙盘，point2 企业墙')
    parser.add_argument('--check', action='store_true', help='仅在本机编译并检查完整轨迹')
    args = parser.parse_args()

    from editor import server

    point = {'point1': 'point_1', 'point2': 'point_2'}[args.point]
    try:
        scene = server.AssetStore().get(server.SCENES[point])
        plans = {point: scene}
        draft = server.initial(plans)
        segments = server.sentence_sections(plans)[0]['segments']
        with TemporaryDirectory(prefix='guidebot-motion-sync-') as directory:
            result = server.prepare(draft, plans, point, segments[0]['id'],
                                    segments[-1]['id'], state_dir=Path(directory))
            voice = scene['manifest'].get('voice_source', {}).get('voice', '')
            print(f"{args.point} · {voice} · {len(scene['actions']['plans'])} 个正式动作", flush=True)
            command = [sys.executable, str(server.REHEARSAL / 'rehearse.py'),
                       '--result', result['path']]
            if not args.check:
                command.append('--robot')
            return subprocess.run(command).returncode
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f'导览试播准备失败：{error}\n')
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    raise SystemExit(main())

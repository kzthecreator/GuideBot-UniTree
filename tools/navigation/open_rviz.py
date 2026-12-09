#!/usr/bin/env python3
"""Open the current user's RViz monitor; never sends a navigation goal."""
import argparse
from pathlib import Path
import sys
_repo=next(p for p in Path(__file__).resolve().parents
           if (p/'main.py').is_file() and (p/'GuideBot').is_dir())
sys.path.insert(0,str(_repo))


def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    from GuideBot.navigation.assets import load_navigation
    from GuideBot.navigation.stack import require_navigation
    from GuideBot.navigation.initialization import ensure_rviz
    require_navigation(load_navigation()['map_id'])
    ensure_rviz()


if __name__=='__main__':
    try:main()
    except Exception as error:
        print('RViz打开失败：'+str(error),file=sys.stderr)
        if sys.stdin.isatty():
            try:input('按Enter关闭此窗口。')
            except (EOFError,KeyboardInterrupt):pass
        raise SystemExit(1)

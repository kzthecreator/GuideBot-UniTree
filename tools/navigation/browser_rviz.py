#!/usr/bin/env python3
"""Mac browser RViz: manual start/stop/status, observes the existing navigation stack."""
import argparse
import json
import os
from pathlib import Path
import signal
import sys
import time
root=next(p for p in Path(__file__).resolve().parents if (p/'main.py').is_file() and (p/'GuideBot').is_dir())
sys.path.insert(0,str(root))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('start','status','stop','_worker'),metavar='{start,status,stop}')
    parser.add_argument('--port',type=int,default=6080)
    parser.add_argument('--directory',type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args(argv)
    if not 1024<=args.port<=65535:parser.error('port must be 1024..65535')
    from GuideBot.navigation import browser_monitor as monitor
    if args.action=='_worker':
        if args.directory is None or args.directory.resolve().parent!=monitor.BASE.resolve():parser.error('invalid worker directory')
        return monitor.worker(args.directory.resolve(),args.port)
    if args.action=='start':return monitor.start(args.port)
    result=monitor.current()
    if args.action=='status':
        print(json.dumps(result[1] if result else {'state':'stopped'},ensure_ascii=False,indent=2));return 0
    if result:
        directory,state=result;os.kill(state['pid'],signal.SIGTERM)
        for _ in range(100):
            if not monitor.worker_alive(state['pid'],directory):break
            time.sleep(.1)
        else:raise RuntimeError('浏览器监控未在10秒内停止；请检查worker.log')
    print('浏览器监控已停止；导航栈不受影响。')
    return 0


if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as error:
        print(str(error),file=sys.stderr);raise SystemExit(1)

#!/usr/bin/env python3
"""Teammate-facing control channel for the guided tour (new file).

Reads logs/tour_status.json (written by run_tour_nav.py) and writes
logs/tour_command.json with {run, seq, command, written}. Commands:
  status  print the current stage/point summary
  next    resume after narration at the current point (only while arrived)
  stop    abort the tour (works during a leg too)

Run on the host:  python3 scripts/tour_ctl.py status|next|stop
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / 'runtime/navigation/g1_nav2'
STATUS = ROOT/'logs'/'tour_status.json'
COMMAND = ROOT/'logs'/'tour_command.json'


def read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status', 'next', 'stop'))
    args = parser.parse_args()
    status = read(STATUS)
    if not status:
        raise SystemExit('no tour status; start run_tour_nav.py first')
    if args.action == 'status':
        print(json.dumps(status, indent=1))
        return
    run = status.get('run')
    stage = status.get('stage')
    if not run:
        raise SystemExit('status has no run tag; the tour is not active')
    if stage in ('warming', 'ready_for_enable'):
        raise SystemExit('tour still starting (stage '+str(stage)+'); nothing to command')
    if stage in ('finishing', 'done'):
        raise SystemExit('tour already ended (stage '+str(stage)+', error '+str(status.get('error'))+')')
    if args.action == 'next' and stage != 'arrived':
        raise SystemExit('robot is not at a narration point (stage '+str(stage)+')')
    previous = read(COMMAND)
    seq = int(previous['seq'])+1 if previous.get('run') == run and isinstance(previous.get('seq'), int) else 1
    data = dict(run=run, seq=seq, command=args.action, written=time.time(),
                point=status.get('point'), stage=stage)
    temporary = str(COMMAND)+'.tmp'
    Path(temporary).write_text(json.dumps(data))
    os.replace(temporary, str(COMMAND))
    print(json.dumps(data))
    if not sys.stdout.isatty():
        return
    for _ in range(40):
        time.sleep(.25)
        current = read(STATUS)
        if current.get('run') != run:
            break
        if args.action == 'next' and current.get('stage') not in ('arrived',):
            break
        if args.action == 'stop' and current.get('stage') in ('finishing', 'done'):
            break
    print(json.dumps(read(STATUS), indent=1))


if __name__ == '__main__':
    main()

"""Run-fenced worker-done handoff, independent of process teardown."""
import json
import os
from pathlib import Path
import time


def worker_done(path, run):
    try:
        state = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return False
    return bool(isinstance(state, dict) and state.get('run') == run and
                state.get('stage') == 'done' and not state.get('error') and
                not state.get('speed_limit05_restore_error') and
                state.get('speed_limit05_active') is not True)


def publish_handoff(path, run):
    target = Path(path)
    temporary = target.with_name(target.name+'.tmp')
    temporary.write_text(json.dumps(dict(run=run, quiesced=True,
                         worker_done=True, pid=os.getpid(), monotonic=time.monotonic())))
    temporary.replace(target)

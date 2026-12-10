"""Run-fenced, expiring two-phase departure permission; no ROS or hardware."""
import json
import time
from pathlib import Path


def committed(path, run, now=None):
    try:
        data = json.loads(Path(path).read_text())
        expires = data.get('expires')
        return (data.get('run') == run and type(expires) in (int, float)
                and 0 < expires - (time.time() if now is None else now) <= 120.)
    except (OSError, ValueError, TypeError):
        return False


def write_bootstrap(path, run):
    path=Path(path)
    temporary=path.with_suffix('.pending')
    temporary.write_text(json.dumps(dict(run=run)))
    temporary.replace(path)

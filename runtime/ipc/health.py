"""Local timings for health RPC hops; never record request bodies or errors."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import time


@contextmanager
def health_span(root, component, stage, *, enabled=True):
    if not enabled:
        yield
        return
    started = time.monotonic()
    outcome = 'ok'
    try:
        yield
    except BaseException as error:
        outcome = type(error).__name__
        raise
    finally:
        row = dict(time=time.time(), started_monotonic=started,
                   duration_ms=(time.monotonic()-started)*1000,
                   component=component, stage=stage, outcome=outcome)
        try:
            # One append per record, including across ROS/host processes.
            fd = os.open(str(Path(root)/'health-checks.jsonl'),
                         os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.write(fd, (json.dumps(row)+'\n').encode())
            finally:
                os.close(fd)
        except OSError:
            pass  # Diagnostics must not break the health check itself.

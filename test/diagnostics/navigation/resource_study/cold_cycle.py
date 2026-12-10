"""Measure only this study's cold stop/start and arrival of fresh node data."""
import argparse
import json
from pathlib import Path
import subprocess
import time
p=argparse.ArgumentParser();p.add_argument('--state',required=True);a=p.parse_args();state=Path(a.state)
start=time.monotonic();subprocess.run(['docker','stop','-t','3','guidebot-resource-study'],check=True,capture_output=True);stopped=time.monotonic()
for name in ['ready.json','status.json','command.json','result.json']:(state/name).unlink(missing_ok=True)
subprocess.run(['docker','start','guidebot-resource-study'],check=True,capture_output=True)
deadline=time.monotonic()+60
while time.monotonic()<deadline:
 if (state/'ready.json').exists():
  ready=json.loads((state/'ready.json').read_text());break
 time.sleep(.1)
else:raise RuntimeError('Cold restart not ready')
r=dict(stop_s=stopped-start,start_to_ready_s=time.monotonic()-stopped,ready=ready)
(state/'cold-cycle.json').write_text(json.dumps(r));print(json.dumps(r))

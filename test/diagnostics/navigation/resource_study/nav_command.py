"""Control only the disposable resource-study container through its mounted file."""
import argparse
import json
from pathlib import Path
import time
p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('op');a=p.parse_args();state=Path(a.state)
seq=time.time_ns();path=state/'command.json';temp=path.with_suffix('.tmp');temp.write_text(json.dumps(dict(seq=seq,op=a.op)));temp.replace(path)
end=time.monotonic()+60
while time.monotonic()<end:
 try:r=json.loads((state/'result.json').read_text())
 except (OSError,ValueError):r={}
 if r.get('seq')==seq:
  with (state/'transitions.jsonl').open('a') as f:f.write(json.dumps(r)+'\n')
  print(json.dumps(r))
  if r.get('error'):raise SystemExit(1)
  break
 time.sleep(.05)
else:raise TimeoutError(a.op)

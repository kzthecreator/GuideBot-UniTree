"""Pin only the explicitly named disposable experiment tree, never production."""
import json
import argparse
import os
from pathlib import Path
import subprocess
parser=argparse.ArgumentParser();parser.add_argument('--cpus',default='2,3,4,5,6,7');args=parser.parse_args()
cpus={int(v) for v in args.cpus.split(',')}
pids=[int(v) for v in subprocess.check_output(['docker','top','guidebot-resource-study','-eo','pid'],text=True).splitlines()[1:]]
original={}
for pid in pids:
 for task in (Path('/proc')/str(pid)/'task').iterdir():
  try:
   tid=int(task.name);original[tid]=sorted(os.sched_getaffinity(tid));os.sched_setaffinity(tid,cpus)
  except ProcessLookupError:pass
print(json.dumps(dict(threads=len(original),cpus=sorted(cpus))))

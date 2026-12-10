"""Exercise actual host lifecycle/watchers against isolated domain93, without goals."""
import argparse,json,subprocess,sys,time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[4]))
from GuideBot.navigation import lifecycle as life
from GuideBot.navigation.runtime_client import NavigationRuntime
p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--rounds',type=int,default=3);a=p.parse_args();root=Path(a.state)
client=NavigationRuntime(root/'nav',token='retained-study');config=dict(map_id='lab_20261130')

def check(token=None):
 data=json.loads(subprocess.check_output(['docker','inspect','guidebot-retained-study'],text=True))[0]
 if token is not None and data['Args'][-1]!=token and not data['Args'][-1].endswith('--token '+token):raise RuntimeError('Wrong experiment token')
 mounts={r['Destination']:Path(r['Source']).resolve() for r in data['Mounts']}
 for key in ['scripts','config','maps']:
  if mounts.get('/work/'+key)!=(life.NAV/key).resolve():raise RuntimeError('Wrong source checkout')
 if mounts['/work/runtime']!=(root/'runtime').resolve():raise RuntimeError('Wrong experiment runtime')

def watcher(checkpoint):
 return ['bash','--noprofile','--norc','-c',
  'source "$1" >/dev/null && shift && export ROS_DOMAIN_ID=93 ROS_LOCALHOST_ONLY=0 CYCLONEDDS_URI=file://'+str(life.NAV/'config/cyclone_preview.xml')+' && exec /usr/bin/python3 "$@"',
  'guidebot-isolated-watch',str(life.REPO/'runtime/navigation/env.sh'),str(life.NAV/'scripts/stationary_watch.py'),'--checkpoint',str(checkpoint)]

def runtime_factory(*args,**kwargs):return NavigationRuntime(root/'nav',token=kwargs.get('token'),stopping=kwargs.get('stopping'))

records=[];checkpoint=root/'pose-checkpoint.json'
with patch.object(life,'NavigationRuntime',side_effect=runtime_factory),patch.object(life,'CONTAINER','guidebot-retained-study'),patch.object(life,'assert_checkout',side_effect=check),patch.object(life,'watcher_command',side_effect=watcher):
 first=client.call('standby',bridge_stopped=True)
 life.snapshot(config,checkpoint,'point0',pose=first['pose'],runtime_token=client.token)
 stack=life.StationaryStack(config,checkpoint,emit=lambda kind,**fields:print(json.dumps(dict(event=kind,**fields)),flush=True))
 for i in range(a.rounds):
  began=time.monotonic();stack.resume();records.append(dict(operation='resume',round=i+1,seconds=time.monotonic()-began));print(json.dumps(records[-1]),flush=True)
  began=time.monotonic();stack.suspend('point1');records.append(dict(operation='standby',round=i+1,seconds=time.monotonic()-began));print(json.dumps(records[-1]),flush=True)
(root/'host-lifecycle-cycles.json').write_text(json.dumps(records,indent=2))

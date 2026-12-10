"""Real 05 preparation in domain93 with a Unix sink, no hardware publisher/commit.
Requires isolated guidebot-retained-study and fixture_relay, already localized.
"""
import argparse,json,os,socket,subprocess,sys,threading,time,uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[4]))
from GuideBot.navigation.runtime_client import NavigationRuntime
p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--resume',action='store_true');p.add_argument('--stop-at-geometry',action='store_true');a=p.parse_args();root=Path(a.state)
client=NavigationRuntime(root/'nav',token='retained-study')
if client.status()['mode']!=('standby' if a.resume else 'active'):raise RuntimeError('Wrong isolated runtime mode')
run=uuid.uuid4().hex;lease=root/'nav/full_tour_lease.json';stop=threading.Event();packets=[]
sockpath=root/'runtime/prep.sock';sockpath.unlink(missing_ok=True)
sock=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);sock.bind(str(sockpath));sock.settimeout(.1)
def sink():
 while not stop.is_set():
  try:packets.append(json.loads(sock.recv(4096)))
  except socket.timeout:pass
thread=threading.Thread(target=sink);thread.start()
def refresh():
 while not stop.is_set():
  tmp=lease.with_suffix('.tmp');tmp.write_text(json.dumps(dict(run=run,expires=time.time()+5)));tmp.replace(lease);stop.wait(.5)
keeper=threading.Thread(target=refresh);keeper.start()
route=dict(points=[dict(id='point2',x=-.6505767703,y=-2.7220633,yaw=2.27934,audience_yaw=-.4891)])
(root/'nav/prep-route.json').write_text(json.dumps(route));(root/'runtime/commit.json').unlink(missing_ok=True)
args=['/work/runtime/prep.sock','/work/runtime/prep.enable','/work/logs/prep-status.json','/work/logs/prep-command.json',
 '1','/work/logs/prep-route.json','.8','0',run,'0','','apply','nearest','off','.85','.3','apply','audience','8','0','3','5','2']
status=root/'nav/prep-status.json';status.unlink(missing_ok=True)
started=time.monotonic();events=[];prepared=None
with (root/'prep-worker.log').open('w') as log:
 process=subprocess.Popen(['docker','exec','-e','GUIDEBOT_PREPARE_FILE=/work/runtime/commit.json','guidebot-retained-study','bash','-c',
  'source /opt/ros/humble/setup.bash && exec python3 /work/scripts/tour_integrated_05.py --worker "$@"','bash']+args,stdout=log,stderr=subprocess.STDOUT)
 try:
  if a.resume:client.call('resume',pose=json.loads((root/'pose-checkpoint.json').read_text())['pose'])
  last=None
  while time.monotonic()-started<75 and process.poll() is None:
   try:data=json.loads(status.read_text())
   except (OSError,ValueError):data={}
   signature=(data.get('stage'),data.get('recovery'))
   if signature!=last:events.append(dict(seconds=time.monotonic()-started,state=data));last=signature
   if data.get('stage')=='prepared':
    prepared=time.monotonic()-started
    # Hold the actual worker for 1s without ever writing a departure permit.
    stop.wait(1);break
   if a.stop_at_geometry and data.get('stage')=='checking_departure':break
   if data.get('error'):break
   stop.wait(.05)
 finally:
  cancel_started=time.monotonic()
  command=root/'nav/prep-command.json';tmp=command.with_suffix('.tmp')
  tmp.write_text(json.dumps(dict(run=run,seq=1,command='stop',written=time.time())));tmp.replace(command)
  try:process.wait(timeout=12)
  except subprocess.TimeoutExpired:process.terminate();process.wait(timeout=5)
  cleanup_s=time.monotonic()-cancel_started
  stop.set();thread.join();keeper.join();sock.close();sockpath.unlink(missing_ok=True)
result=dict(prepared_s=prepared,cleanup_s=cleanup_s,events=events,packets=len(packets),
 nonzero_packets=sum(any(p.get('velocity',[])) for p in packets),no_hardware_bridge=True,committed=False)
(root/'prepared-departure.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
if (prepared is None and not a.stop_at_geometry) or result['nonzero_packets']:raise SystemExit(1)

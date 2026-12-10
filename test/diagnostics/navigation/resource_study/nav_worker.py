"""Isolated-domain stationary Nav2 resource experiment. Never creates a hardware bridge.

Only fixture sensor topics and an isolated initialpose are published. No goal,
cmd_vel subscription bridge, Unitree SDK, microphone or speaker is created.
"""
import json
import math
import os
from pathlib import Path
import pickle
import signal
import subprocess
import time
import rclpy
from rclpy.serialization import deserialize_message
from rclpy.qos import qos_profile_sensor_data
from nav_msgs.msg import Odometry,OccupancyGrid
from sensor_msgs.msg import PointCloud2,LaserScan
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav2_msgs.srv import ManageLifecycleNodes
from std_msgs.msg import String
from lifecycle_msgs.srv import GetState

# Cyclone already pins loopback; ROS_LOCALHOST_ONLY=1 duplicates lo in Humble.
os.environ['ROS_LOCALHOST_ONLY']='0'
if os.environ.get('ROS_DOMAIN_ID')!='93':raise RuntimeError('Resource experiment requires isolated ROS domain93')
os.environ.setdefault('ROS_LOG_DIR','/study/nav-logs/ros')
STATE=Path('/study');logs=STATE/'nav-logs';logs.mkdir(exist_ok=True)
rclpy.init();node=rclpy.create_node('guidebot_isolated_resource_study')
samples=pickle.loads((STATE/'sensors.pkl').read_bytes());processes={};streams={};replaying=True;counts={};initial=False
for key in samples:
 cls=PointCloud2 if key=='cloud' else Odometry
 samples[key]=[deserialize_message(v,cls) for v in samples[key]]
pubs={k:node.create_publisher(PointCloud2 if k=='cloud' else Odometry,'/guidebot/sensors/'+k,qos_profile_sensor_data) for k in samples}
initialpub=node.create_publisher(PoseWithCovarianceStamped,'/initialpose',10)
subscriptions=[]
for topic,cls in [('/scan',LaserScan),('/amcl_pose',PoseWithCovarianceStamped),('/local_costmap/costmap',OccupancyGrid),('/global_costmap/costmap',OccupancyGrid),('/guidebot/nav2/guard_status',String),('/initialpose',PoseWithCovarianceStamped)]:
 def observed(msg,topic=topic):counts[topic]=dict(count=counts.get(topic,{}).get('count',0)+1,at=time.monotonic())
 subscriptions.append(node.create_subscription(cls,topic,observed,qos_profile_sensor_data))
indexes={k:0 for k in samples}
def publish(key):
 if not replaying:return
 rows=samples[key];msg=rows[indexes[key]%len(rows)];indexes[key]+=1
 msg.header.stamp=node.get_clock().now().to_msg()
 pubs[key].publish(msg)
replay_timers=[node.create_timer(.1 if key=='cloud' else .02,lambda k=key:publish(k)) for key in samples]

def start(role,argv):
 stream=(logs/(role+'.log')).open('a');streams[role]=stream
 processes[role]=subprocess.Popen(argv,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)

def stop(role):
 process=processes.pop(role,None)
 if process is not None:
  os.killpg(process.pid,signal.SIGINT)
  try:process.wait(timeout=12)
  except subprocess.TimeoutExpired:
   os.killpg(process.pid,signal.SIGTERM);process.wait(timeout=5)
  streams.pop(role).close()

def atomic(path,data):
 temp=path.with_suffix('.tmp');temp.write_text(json.dumps(data));temp.replace(path)

def spin_until(predicate,timeout):
 deadline=time.monotonic()+timeout
 while time.monotonic()<deadline:
  if predicate():return True
  rclpy.spin_once(node,timeout_sec=.01)
 return bool(predicate())

def manage(name,command):
 client=node.create_client(ManageLifecycleNodes,'/lifecycle_manager_'+name+'/manage_nodes')
 try:
  if not spin_until(client.service_is_ready,15):raise RuntimeError('No lifecycle service '+name)
  request=ManageLifecycleNodes.Request();request.command=command
  future=client.call_async(request)
  if not spin_until(future.done,25) or not future.result().success:raise RuntimeError('Lifecycle transition failed '+name)
 finally:node.destroy_client(client)

def active(name):
 client=node.create_client(GetState,'/'+name+'/get_state')
 try:
  if not spin_until(client.service_is_ready,20):return False
  deadline=time.monotonic()+30
  while time.monotonic()<deadline:
   f=client.call_async(GetState.Request())
   if spin_until(f.done,5) and f.result().current_state.id==3:return True
   spin_until(lambda:False,.1)
  return False
 finally:node.destroy_client(client)

def init_pose():
 if not spin_until(lambda:initialpub.get_subscription_count()>0,10):raise RuntimeError('AMCL initialpose subscriber missing')
 msg=PoseWithCovarianceStamped();msg.header.frame_id='map';msg.header.stamp=node.get_clock().now().to_msg()
 point=json.loads(Path('/repo/assets/navigation/points.json').read_text())['points']['point2']
 msg.pose.pose.position.x=point['x'];msg.pose.pose.position.y=point['y'];msg.pose.pose.orientation.z=math.sin(point['yaw']/2);msg.pose.pose.orientation.w=math.cos(point['yaw']/2)
 msg.pose.covariance[0]=msg.pose.covariance[7]=.04;msg.pose.covariance[35]=.007615
 before=counts.get('/amcl_pose',{}).get('count',0);initialpub.publish(msg)
 if not spin_until(lambda:counts.get('/amcl_pose',{}).get('count',0)>before,15):raise RuntimeError('No new AMCL feedback')

def ready_nav():
 if not all(active(name) for name in ['planner_server','controller_server','bt_navigator']):raise RuntimeError('Nav2 not active')

start('inputs',['python3','/experiment/input_worker.py'])
start('localization',['ros2','launch','/work/scripts/nav2_localization.launch.py','map:=/work/maps/lab_20261130.yaml'])
start('updates',['python3','/work/scripts/maintain_motion_localization.py'])
start('navigation',['ros2','launch','/work/scripts/nav2_speed04_guard_055_squeeze_07_turn.launch.py'])
try:
 if not active('amcl'):raise RuntimeError('AMCL not active')
 init_pose();ready_nav()
 atomic(STATE/'ready.json',dict(at=time.monotonic(),counts=counts,processes={k:v.pid for k,v in processes.items()},domain=os.environ['ROS_DOMAIN_ID']))
 last=0;last_status=0
 while True:
  rclpy.spin_once(node,timeout_sec=.01 if replaying else .1)
  now=time.monotonic()
  if now-last_status>=.5:
   atomic(STATE/'status.json',dict(at=now,counts=counts,replaying=replaying,processes={k:dict(pid=v.pid,exit=v.poll()) for k,v in processes.items()}));last_status=now
  try:command=json.loads((STATE/'command.json').read_text())
  except (OSError,ValueError):continue
  if command.get('seq',0)<=last:continue
  last=command['seq'];op=command['op'];started=time.monotonic();error=None
  before={k:v['count'] for k,v in counts.items()}
  try:
   if op=='pause_nav':manage('navigation_guard',1)
   elif op=='resume_nav':
    manage('navigation_guard',2);ready_nav()
    if not spin_until(lambda:all(counts.get(k,{}).get('count',0)>before.get(k,0) for k in ['/local_costmap/costmap','/global_costmap/costmap']),10):raise RuntimeError('No fresh costmaps after resume')
   elif op=='reset_nav':manage('navigation_guard',3)
   elif op=='startup_nav':
    manage('navigation_guard',0);ready_nav()
    if not spin_until(lambda:all(counts.get(k,{}).get('count',0)>before.get(k,0) for k in ['/local_costmap/costmap','/global_costmap/costmap']),10):raise RuntimeError('No fresh costmaps after startup')
   elif op=='pause_localization':manage('localization_preview',1)
   elif op=='resume_localization':
    manage('localization_preview',2)
    if not spin_until(lambda:counts.get('/amcl_pose',{}).get('count',0)>before.get('/amcl_pose',0),10):raise RuntimeError('No fresh AMCL after resume')
   elif op=='stop_sensors':
    replaying=False
    for timer in replay_timers:timer.cancel()
   elif op=='start_sensors':
    replaying=True
    for timer in replay_timers:timer.reset()
   elif op=='stop_helpers':
    stop('updates')
    for proc in Path('/proc').iterdir():
     if not proc.name.isdigit():continue
     try:
      args=(proc/'cmdline').read_bytes().split(b'\0')
      if len(args)>1 and args[1]==b'/work/scripts/velocity_guard_turn4.py':
       os.kill(int(proc.name),signal.SIGINT)
       if not spin_until(lambda:not proc.exists() or (proc/'stat').read_text().rsplit(') ',1)[1].startswith('Z'),4):raise RuntimeError('Guard did not stop')
     except FileNotFoundError:pass
   elif op=='resume_inputs_with_localization':
    start('updates',['python3','/work/scripts/maintain_motion_localization.py'])
    start('guard',['python3','/work/scripts/velocity_guard_turn4.py','--ros-args','--params-file','/work/config/nav2_speed04_guard_055_squeeze_07_turn.yaml'])
    replaying=True
    for timer in replay_timers:timer.reset()
    if not spin_until(lambda:all(counts.get(k,{}).get('count',0)>before.get(k,0) for k in ['/scan','/amcl_pose','/guidebot/nav2/guard_status']),10):raise RuntimeError('No fresh localization/guard data')
   elif op=='stop_navigation':stop('navigation')
   elif op=='start_navigation':start('navigation',['ros2','launch','/work/scripts/nav2_speed04_guard_055_squeeze_07_turn.launch.py']);ready_nav()
   elif op=='stop':break
   else:raise ValueError('unknown operation')
  except Exception as exc:error=type(exc).__name__+': '+str(exc)
  atomic(STATE/'result.json',dict(seq=last,op=op,duration_s=time.monotonic()-started,error=error,counts_before=before,counts_after=counts))
finally:
 for role in list(reversed(processes)):stop(role)
 node.destroy_node();rclpy.shutdown()

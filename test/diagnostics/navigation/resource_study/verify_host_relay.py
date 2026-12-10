"""Actual Foxy Relay → Humble receiver in isolated ROS93; never motion.

Run with /usr/bin/python3 after sourcing runtime/navigation/env.sh, with
ROS_DOMAIN_ID=93 and the loopback CycloneDDS configuration.
"""
import os,sys,socket,tempfile,subprocess,time,json,pickle,importlib.util,uuid
from pathlib import Path
import rclpy
from rclpy.serialization import deserialize_message
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2
from nav_msgs.msg import Odometry
if os.environ.get('ROS_DOMAIN_ID')!='93':raise RuntimeError('Requires isolated ROS93')
repo=Path(__file__).resolve().parents[4];script=repo/'runtime/navigation/g1_nav2/scripts/host_sensor_bridge.py'
spec=importlib.util.spec_from_file_location('production_relay',script);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
fixture=pickle.loads(Path('/home/fk/.local/state/guidebot/diagnostics/navigation-resource-20261210/sensors.pkl').read_bytes())
root=Path('/home/fk/.local/state/guidebot/diagnostics/relay-foxy-fix-20261210');root.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='guidebot-real-relay-',dir='/tmp') as directory:
 d=Path(directory);sock=d/'sensor.sock';flow=d/'flow.json'
 server=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);server.bind(str(sock));os.chmod(sock,0o600);server.listen(1);server.setblocking(False)
 rclpy.init();node=mod.Relay(server,str(flow),'smoke')
 pubodom=node.create_publisher(Odometry,'/dog_odom',qos_profile_sensor_data)
 pubcloud=node.create_publisher(PointCloud2,'/utlidar/cloud_livox_mid360',qos_profile_sensor_data)
 odom=deserialize_message(fixture['body_odom'][0],Odometry);cloud=deserialize_message(fixture['cloud'][0],PointCloud2)
 def publish():
  stamp=node.get_clock().now().to_msg();odom.header.stamp=stamp;cloud.header.stamp=stamp
  pubodom.publish(odom);pubcloud.publish(cloud)
 node.create_timer(.05,publish)
 name='guidebot-real-relay-'+uuid.uuid4().hex[:8]
 command=['docker','run','--rm','--name',name,'--network','host','--user',str(os.getuid())+':'+str(os.getgid()),
  '-e','ROS_DOMAIN_ID=93','-e','ROS_LOCALHOST_ONLY=0','-e','CYCLONEDDS_URI=file:///work/config/cyclone_preview.xml',
  '-e','ROS_LOG_DIR=/tmp/relay-ros','--entrypoint','/bin/bash',
  '-v',str(repo/'runtime/navigation/g1_nav2/config')+':/work/config:ro',
  '-v',str(repo/'runtime/navigation/g1_nav2/scripts')+':/work/scripts:ro','-v',str(d)+':/relay',
  'guidebot-nav2:humble','-c','source /opt/ros/humble/setup.bash && exec python3 /work/scripts/container_sensor_bridge.py --socket /relay/sensor.sock --duration 10']
 with (root/'humble-receiver.log').open('w') as output:
  process=subprocess.Popen(command,stdout=output,stderr=subprocess.STDOUT);began=time.monotonic();phase=0
  try:
   while process.poll() is None and time.monotonic()-began<25:
    elapsed=time.monotonic()-began
    if phase==0 and elapsed>3:flow.write_text(json.dumps(dict(token='smoke',enabled=False)));phase=1
    elif phase==1 and elapsed>5:flow.write_text(json.dumps(dict(token='smoke',enabled=True)));phase=2
    rclpy.spin_once(node,timeout_sec=.02)
   code=process.wait(timeout=3)
   assert code==0,code
  finally:
   subprocess.run(['docker','stop','-t','1',name],capture_output=True,timeout=8)
   node.destroy_node();rclpy.shutdown();server.close()
 rows=[]
 for line in (root/'humble-receiver.log').read_text().splitlines():
  try:rows.append(json.loads(line))
  except ValueError:pass
 result=rows[-1];assert result['received']['body_odom']>0 and result['received']['cloud']>0
 assert result['received']['reconnections']>=1
 (root/'result.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))

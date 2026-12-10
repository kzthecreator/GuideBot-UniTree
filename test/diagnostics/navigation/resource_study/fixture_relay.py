"""Replay captured CDR to the real receiver; publish raw odom only in domain93."""
import argparse,json,pickle,socket,struct,time,os
from pathlib import Path
import rclpy
from rclpy.serialization import deserialize_message,serialize_message
from rclpy.qos import qos_profile_sensor_data
from nav_msgs.msg import Odometry
from sensor_msgs.msg import PointCloud2
p=argparse.ArgumentParser();p.add_argument('--fixture',required=True);p.add_argument('--socket',required=True);p.add_argument('--flow-file',required=True);p.add_argument('--token',required=True);a=p.parse_args()
if os.environ.get('ROS_DOMAIN_ID')!='93':raise RuntimeError('Fixture requires isolated domain93')
rclpy.init();node=rclpy.create_node('guidebot_recorded_sensor_fixture');raw=node.create_publisher(Odometry,'/dog_odom',qos_profile_sensor_data)
fixture=pickle.loads(Path(a.fixture).read_bytes());rows={k:[deserialize_message(v,PointCloud2 if k=='cloud' else Odometry) for v in values] for k,values in fixture.items()};indexes={k:0 for k in rows}
server=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);server.bind(a.socket);server.listen(1);server.setblocking(False);client=None;enabled=True

def emit(key):
 global client
 msg=rows[key][indexes[key]%len(rows[key])];indexes[key]+=1;msg.header.stamp=node.get_clock().now().to_msg()
 if key=='body_odom':raw.publish(msg)
 if client is not None and enabled:
  payload=bytes(serialize_message(msg));meta=json.dumps(dict(topic=key,receipt_unix=time.time(),source_stamp=msg.header.stamp.sec+msg.header.stamp.nanosec/1e9)).encode()
  try:client.sendall(struct.pack('!II',len(meta),len(payload))+meta+payload)
  except OSError:client.close();client=None
for key in rows:node.create_timer(.1 if key=='cloud' else .02,lambda k=key:emit(k))
try:
 while rclpy.ok():
  try:
   flow=json.loads(Path(a.flow_file).read_text())
   if flow.get('token')==a.token:enabled=flow.get('enabled') is True
  except (OSError,ValueError):pass
  if not enabled and client is not None:client.close();client=None
  if enabled and client is None:
   try:client,_=server.accept();client.settimeout(.5)
   except BlockingIOError:pass
  rclpy.spin_once(node,timeout_sec=.01)
except KeyboardInterrupt:pass
finally:
 if client is not None:client.close()
 server.close();Path(a.socket).unlink(missing_ok=True);node.destroy_node()
 if rclpy.ok():rclpy.shutdown()

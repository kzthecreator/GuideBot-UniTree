"""Read-only sensor capture. Writes CDR fixtures, never publishes anything."""
import argparse
from pathlib import Path
import pickle
import time
import rclpy
from rclpy.qos import qos_profile_sensor_data
from rclpy.serialization import serialize_message
from sensor_msgs.msg import PointCloud2
from nav_msgs.msg import Odometry

p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--seconds',type=float,default=3)
a=p.parse_args();rclpy.init();node=rclpy.create_node('guidebot_resource_fixture_capture');samples={}
subs=[]
for key,topic,cls in [('cloud','/utlidar/cloud_livox_mid360',PointCloud2),('body_odom','/dog_odom',Odometry)]:
 def receive(msg,key=key):
  rows=samples.setdefault(key,[])
  if len(rows)<40:rows.append(bytes(serialize_message(msg)))
 subs.append(node.create_subscription(cls,topic,receive,qos_profile_sensor_data))
end=time.monotonic()+a.seconds
while time.monotonic()<end:rclpy.spin_once(node,timeout_sec=.05)
node.destroy_node();rclpy.shutdown()
if not all(samples.get(k) for k in ['cloud','body_odom']):raise RuntimeError('No live cloud/odom; fixture not written')
Path(a.output).write_bytes(pickle.dumps(samples));print({k:len(v) for k,v in samples.items()})

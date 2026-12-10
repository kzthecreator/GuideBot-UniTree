"""ROS93 synthetic TF/odom/scan test, no velocity publisher or robot SDK.

The control node stops spinning for 0.65s while sensors keep publishing, then
sensors really stop. Separates executor starvation from genuine stale input.
"""
import argparse,json,os,sys,threading,time
from pathlib import Path
import rclpy
from rclpy.duration import Duration
from rclpy.executors import SingleThreadedExecutor
from geometry_msgs.msg import TransformStamped,PoseWithCovarianceStamped
from nav_msgs.msg import Odometry
from sensor_msgs.msg import LaserScan
from tf2_ros import TransformBroadcaster
from rclpy.qos import qos_profile_sensor_data
from navigation_health_turn09 import NavigationHealth
from motion_interlock import health_error

p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--require-independent',action='store_true');p.add_argument('--health-mode',choices=['independent','shared'],default='independent');p.add_argument('--trace');a=p.parse_args()
if os.getenv('ROS_DOMAIN_ID')!='93':raise RuntimeError('Isolated ROS93 required')
rclpy.init();control=rclpy.create_node('diagnostic_control');publisher=rclpy.create_node('diagnostic_sensors')
health=NavigationHealth(control,independent=a.health_mode=='independent')
diagnostics=None
if a.trace:
 from turn_diagnostics import TurnDiagnostics
 diagnostics=TurnDiagnostics(control,health,Path(a.trace))
executor=SingleThreadedExecutor();executor.add_node(publisher)
transforms=TransformBroadcaster(publisher)
odom_pub=publisher.create_publisher(Odometry,'/odom',qos_profile_sensor_data)
scan_pub=publisher.create_publisher(LaserScan,'/scan',qos_profile_sensor_data)
pose_pub=publisher.create_publisher(PoseWithCovarianceStamped,'/amcl_pose',10)
active=[True]
def tick():
 if not active[0]:return
 now=publisher.get_clock().now();stamp=(now-Duration(seconds=.01)).to_msg()
 odom=Odometry();odom.header.frame_id='odom';odom.header.stamp=stamp;odom.child_frame_id='base_link';odom.pose.pose.orientation.w=1.
 scan=LaserScan();scan.header.frame_id='base_link';scan.header.stamp=stamp;scan.range_min=.1;scan.range_max=5.;scan.ranges=[1.]
 pose=PoseWithCovarianceStamped();pose.header.frame_id='map';pose.header.stamp=stamp;pose.pose.pose.orientation.w=1.
 t1=TransformStamped();t1.header.frame_id='map';t1.child_frame_id='odom';t1.header.stamp=(now+Duration(seconds=.3)).to_msg();t1.transform.rotation.w=1.
 t2=TransformStamped();t2.header=odom.header;t2.child_frame_id='base_link';t2.transform.rotation.w=1.
 transforms.sendTransform([t1,t2]);odom_pub.publish(odom);scan_pub.publish(scan);pose_pub.publish(pose)
publisher.create_timer(.02,tick);thread=threading.Thread(target=executor.spin,daemon=True);thread.start()
result={}
def snapshot():
 values=health.snapshot();now=time.monotonic()
 if diagnostics:diagnostics.record(values,'probe',0.)
 return dict(reason=health_error(values,now),ages_s={k:now-v/1e9 for k,v in values.items() if k.endswith('_ns')},failure=health.last_failure)
try:
 end=time.monotonic()+8
 while time.monotonic()<end:
  rclpy.spin_once(control,timeout_sec=.02)
  if time.monotonic()>end-3 and health_error(health.snapshot(),time.monotonic()) is None:break
 result['initial']=snapshot();assert result['initial']['reason'] is None,result
 time.sleep(.65)  # Simulated control-side stall, publisher still active.
 result['control_stall']=snapshot()
 active[0]=False;time.sleep(.65)
 result['sensor_stall']=snapshot()
 assert result['sensor_stall']['reason'] is not None,result
 if diagnostics:
  assert diagnostics.error is None,diagnostics.error
  assert all(k in diagnostics.receipts for k in ['map->odom','odom->base_link','/odom','/scan','/amcl_pose']),diagnostics.receipts
 if a.require_independent:
  assert result['control_stall']['reason'] is None,result
  active[0]=True;time.sleep(.2)
  assert snapshot()['reason'] is None,result
  health.executor.shutdown(timeout_sec=2.);health.thread.join(2.)
  result['monitor_stopped']=snapshot()
  assert result['monitor_stopped']['reason'] is not None,result
finally:
 if diagnostics:diagnostics.close()
 if hasattr(health,'close'):health.close()
 executor.shutdown();thread.join(2);publisher.destroy_node();control.destroy_node();rclpy.shutdown()
 Path(a.output).write_text(json.dumps(result,indent=2));print(json.dumps(result))

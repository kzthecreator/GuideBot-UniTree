"""Read-only observer for source timing versus the controller's TF cache."""
import json
import math
import os
import threading
import time
import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.qos import qos_profile_sensor_data
from rclpy.time import Time
from tf2_msgs.msg import TFMessage
from nav_msgs.msg import Odometry
from sensor_msgs.msg import LaserScan
from geometry_msgs.msg import PoseWithCovarianceStamped
from motion_interlock import health_error


class TurnDiagnostics:
    def __init__(self,parent,health,path):
        self.health=health;self.lock=threading.Lock();self.receipts={}
        self.last_record=0.;self.last_reason=None;self.error=None;self.closed=False
        self.publishers=[]
        self.stream=path.open('w')
        self.node=rclpy.create_node(parent.get_name()+'_observer',context=parent.context,use_global_arguments=False)
        self.node.create_subscription(TFMessage,'/tf',self.tf,100)
        self.node.create_timer(1.,self.graph)
        for topic,cls in [('/odom',Odometry),('/scan',LaserScan),('/amcl_pose',PoseWithCovarianceStamped)]:
            self.node.create_subscription(cls,topic,lambda msg,t=topic:self.received(t,msg.header),qos_profile_sensor_data)
        self.executor=SingleThreadedExecutor(context=parent.context);self.executor.add_node(self.node)
        self.thread=threading.Thread(target=self.spin,name='turn-observer',daemon=True);self.thread.start()

    def spin(self):
        try:self.executor.spin()
        except Exception as error:
            if not self.closed:self.error=type(error).__name__+': '+str(error)

    def received(self,key,header,gid=None):
        source=header.stamp.sec*10**9+header.stamp.nanosec
        with self.lock:
            count=self.receipts.get(key,{}).get('count',0)+1
            self.receipts[key]=dict(source_ns=source,received_monotonic=time.monotonic(),count=count,
                source_age_at_receive_s=(self.node.get_clock().now().nanoseconds-source)/1e9,publisher_gid=gid)

    def tf(self,message):
        gid=None
        for transform in message.transforms:
            edge=transform.header.frame_id+'->'+transform.child_frame_id
            if edge in ('map->odom','odom->base_link'):self.received(edge,transform.header,gid)

    def graph(self):
        publishers=[dict(name=p.node_name,namespace=p.node_namespace,
            gid=bytes(p.endpoint_gid).hex() if hasattr(p,'endpoint_gid') else None)
            for p in self.node.get_publishers_info_by_topic('/tf')]
        with self.lock:self.publishers=publishers

    def record(self,values,stage,yaw):
        now=time.monotonic();reason=health_error(values,now)
        if now-self.last_record<.1 and reason==self.last_reason:return
        gap=now-self.last_record if self.last_record else None
        self.last_record=now;self.last_reason=reason
        edges={}
        for parent,child in [('map','base_link'),('map','odom'),('odom','base_link')]:
            try:
                value=self.health.buffer.lookup_transform(parent,child,Time())
                source=value.header.stamp.sec*10**9+value.header.stamp.nanosec
                q=value.transform.rotation
                edges[parent+'->'+child]=dict(source_ns=source,source_age_s=(self.node.get_clock().now().nanoseconds-source)/1e9,
                    x=value.transform.translation.x,y=value.transform.translation.y,
                    yaw=math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z)))
            except Exception as error:edges[parent+'->'+child]=dict(error=str(error))
        with self.lock:
            receipt_now=time.monotonic()
            receipts={k:dict(v,receipt_age_s=receipt_now-v['received_monotonic']) for k,v in self.receipts.items()}
            publishers=list(self.publishers)
        row=dict(tf_publishers=publishers,monotonic=now,time=time.time(),stage=stage,odom_yaw=yaw,health=values,reason=reason,
            controller_tf=edges,observer=receipts,observer_error=self.error,observer_thread_alive=self.thread.is_alive(),record_gap_s=gap,
            health_mode='independent' if self.health.independent else 'shared',load_average=list(os.getloadavg()))
        self.stream.write(json.dumps(row,ensure_ascii=False)+'\n');self.stream.flush()

    def close(self):
        if self.closed:return
        self.closed=True;self.executor.shutdown(timeout_sec=2);self.thread.join(2)
        if self.thread.is_alive():raise RuntimeError('Turn observer failed to stop')
        self.node.destroy_node();self.stream.close()

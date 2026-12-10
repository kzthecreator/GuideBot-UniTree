#!/usr/bin/env python3
"""Sensor inputs for an isolated, manually driven mapping trial.

No command subscriptions or motion publishers. Ground fit is for the current
level indoor floor. Horizontal lidar-to-body translation must be measured before
hardware navigation. This is not terrain, stair, or negative-obstacle detection.
"""
import argparse
import json
import math
import time

import numpy as np
import rclpy
from builtin_interfaces.msg import Time
from geometry_msgs.msg import TransformStamped
from nav_msgs.msg import Odometry
from sensor_msgs.msg import LaserScan, PointCloud2
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from tf2_ros import TransformBroadcaster
from sensor_clock import FixedSensorClock
from ground_filter import floor_fit, StationaryGroundCalibration
from isolated_point_filter import IsolatedPointFilter, project_ranges


def seconds(stamp):
    return stamp.sec + stamp.nanosec*1e-9


def stamp_at(value):
    ns = int(value*1e9)
    return Time(sec=ns//1000000000, nanosec=ns%1000000000)


def xyz_array(msg):
    fields = {f.name: f for f in msg.fields}
    if any(k not in fields or fields[k].datatype != 7 for k in ('x','y','z')):
        raise ValueError('Expected float32 xyz fields')
    dtype = np.dtype({'names':['x','y','z'],
        'formats':['>f4' if msg.is_bigendian else '<f4']*3,
        'offsets':[fields[k].offset for k in ('x','y','z')], 'itemsize':msg.point_step})
    a = np.ndarray((msg.height,msg.width), dtype=dtype, buffer=bytes(msg.data),
                   strides=(msg.row_step,msg.point_step))
    p = np.column_stack([a[k].ravel() for k in ('x','y','z')])
    return p[np.isfinite(p).all(axis=1) & (np.linalg.norm(p,axis=1)>.05)]



class Inputs(Node):
    def __init__(self,args):
        super().__init__('guidebot_mapping_inputs')
        self.args = args
        self.origin = None
        self.offset = None
        self.sensor_clock = FixedSensorClock()
        self.last_odom = 0.
        self.calibration = None
        self.ground = StationaryGroundCalibration()
        self.isolated_filter = IsolatedPointFilter()
        self.planar_pose = None
        self.calibration_clouds = []
        self.counts = {'odom':0,'scan':0,'rejected_cloud':0,'rejected_odom_clock':0,'ground_recalibrations':0,'ground_scan_holds':0}
        self.health_previous=dict(self.counts)
        self.raw_counts={'odom':0,'cloud':0}
        self.raw_previous=dict(self.raw_counts)
        self.last_clock_fault=None
        self.last_recoveries=0
        self.create_timer(5.,self.report_health)
        self.tf = TransformBroadcaster(self)
        self.odom_pub = self.create_publisher(Odometry,'/odom',10)
        self.scan_pub = self.create_publisher(LaserScan,'/scan',qos_profile_sensor_data)
        self.obstacle_scan_pub = self.create_publisher(LaserScan,'/scan_obstacles',qos_profile_sensor_data)
        self.create_subscription(Odometry,'/guidebot/sensors/body_odom',self.odom_cb,qos_profile_sensor_data)
        self.create_subscription(PointCloud2,'/guidebot/sensors/cloud',self.cloud_cb,qos_profile_sensor_data)

    def report_health(self):
        output={k:v-self.health_previous[k] for k,v in self.counts.items()}
        raw={k:v-self.raw_previous[k] for k,v in self.raw_counts.items()}
        self.health_previous=dict(self.counts);self.raw_previous=dict(self.raw_counts)
        status=dict(raw_5s=raw,output_5s=output,clock_fault=self.sensor_clock.fault,
                    clock_rejection=self.sensor_clock.last_rejection,
                    clock_offset_s=self.sensor_clock.offset,recoveries=self.sensor_clock.recoveries,
                    recovery_samples=self.sensor_clock.recovery_samples,
                    odom_age_s=None if not self.last_odom else round(time.monotonic()-self.last_odom,3))
        message='navigation.sensor_health '+json.dumps(status)
        # Humble caches severity per caller location. Separate call sites
        # are required when input pauses and healthy INFO becomes WARN.
        if output['scan'] and output['odom']:
            self.get_logger().info(message)
        else:
            self.get_logger().warn(message)

    def odom_cb(self,msg):
        self.raw_counts['odom']+=1
        source = seconds(msg.header.stamp)
        p,q = msg.pose.pose.position,msg.pose.pose.orientation
        yaw = math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))
        if source<=0 or not all(math.isfinite(v) for v in (p.x,p.y,yaw)):
            return
        now = self.get_clock().now().nanoseconds*1e-9
        self.sensor_clock.observe(source,now)
        if self.sensor_clock.fault!=self.last_clock_fault:
            if self.sensor_clock.fault:
                self.get_logger().error('navigation.clock_fault '+self.sensor_clock.fault+
                    '；暂停输出，等待连续稳定且新鲜的数据，不重置时间基准')
            self.last_clock_fault=self.sensor_clock.fault
        if self.sensor_clock.recoveries!=self.last_recoveries:
            self.last_recoveries=self.sensor_clock.recoveries
            self.get_logger().warn('navigation.clock_recovered 稳定窗口验证通过，恢复输出；请核对定位')
        if self.offset is None:
            if self.sensor_clock.offset is None:
                return
            self.offset = self.sensor_clock.offset
            self.origin = (p.x,p.y,yaw)
            self.get_logger().warn('启动估计传感器时钟偏移 %.3fs；允许有界向过去修正，拒绝时钟跳变/未来/超过0.5秒数据，正式运行仍需校时' % self.offset)
        self.offset=self.sensor_clock.offset
        corrected = self.sensor_clock.correct(source,now)
        if corrected is None:
            self.counts['rejected_odom_clock'] += 1
            return
        self.last_odom = time.monotonic()
        x0,y0,a0 = self.origin
        dx,dy = p.x-x0,p.y-y0
        x,y = math.cos(a0)*dx+math.sin(a0)*dy,-math.sin(a0)*dx+math.cos(a0)*dy
        angle = yaw-a0
        self.planar_pose = (x,y,angle)
        self.ground.observe_motion(time.monotonic(), x, y, angle)
        out = Odometry()
        out.header.stamp = stamp_at(corrected)
        out.header.frame_id,out.child_frame_id = 'odom','base_link'
        out.pose.pose.position.x,out.pose.pose.position.y = x,y
        out.pose.pose.orientation.z = math.sin(angle/2)
        out.pose.pose.orientation.w = math.cos(angle/2)
        # The native velocity frame has not been calibrated: derive velocity
        # later before enabling feedback control. Mapping uses only pose TF.
        out.pose.covariance[0] = out.pose.covariance[7] = .02
        out.pose.covariance[35] = .03
        self.odom_pub.publish(out)
        tf = TransformStamped()
        tf.header = out.header
        tf.child_frame_id = out.child_frame_id
        tf.transform.translation.x,tf.transform.translation.y = x,y
        tf.transform.rotation = out.pose.pose.orientation
        self.tf.sendTransform(tf)
        self.counts['odom'] += 1

    def cloud_cb(self,msg):
        self.raw_counts['cloud']+=1
        if self.offset is None or time.monotonic()-self.last_odom>.5:
            return
        source = seconds(msg.header.stamp)
        now = self.get_clock().now().nanoseconds*1e-9
        corrected = self.sensor_clock.correct(source,now)
        if corrected is None:
            self.counts['rejected_cloud'] += 1
            return
        try:
            points = xyz_array(msg)
        except (ValueError,TypeError):
            return
        if self.calibration is None:
            self.calibration_clouds.append(points[::4])
            if len(self.calibration_clouds)<5:
                return
            self.calibration = floor_fit(np.concatenate(self.calibration_clouds))
            self.calibration_clouds.clear()
            if self.calibration is None:
                self.get_logger().warn('地面标定未通过；保持站稳、让开前方地面；不输出激光')
                return
            self.ground.initialize(self.calibration)
            r,height = self.calibration
            self.get_logger().warn('地面标定候选 height=%.3fm, rotation=%s；需RViz现场核对，仅手动建图' % (height,r.tolist()))
        check_time = time.monotonic()
        if self.args.adaptive_ground and self.ground.should_fit(check_time):
            was_blocked = self.ground.blocked
            if self.ground.consider(floor_fit(points), check_time):
                self.calibration = self.ground.current
                self.isolated_filter.reset()
                self.counts['ground_recalibrations'] += 1
                r,height = self.calibration
                self.get_logger().warn('站稳后地面校正已更新 height=%.3fm, rotation=%s；请核对墙线，运动桥需按原联锁重新确认' % (height,r.tolist()))
            elif self.ground.blocked and not was_blocked:
                self.get_logger().warn('检测到地面姿态变化，暂缓扫描，等待站稳后的连续地面拟合确认；不切换运动模式')
        if self.ground.blocked:
            self.counts['ground_scan_holds'] += 1
            return
        rotation,height = self.calibration
        upright = points@rotation.T
        above = upright[:,2]+height
        keep = (above>.15)&(above<1.65)
        x = upright[keep,0]+self.args.lidar_x
        y = upright[keep,1]+self.args.lidar_y
        obstacle_points = np.column_stack((x,y,above[keep]))
        ranges = project_ranges(obstacle_points)
        step = 2*math.pi/720
        scan = LaserScan()
        scan.header.stamp = stamp_at(corrected)
        scan.header.frame_id = 'base_link'
        scan.angle_min,scan.angle_increment = -math.pi,step
        scan.angle_max = -math.pi+719*step
        scan.range_min,scan.range_max = .5,10.
        scan.scan_time = .1
        scan.ranges = ranges.tolist()
        self.scan_pub.publish(scan)
        if self.args.filter_isolated_points:
            # Keep raw /scan intact for AMCL and existing stopping checks.
            try:
                filtered = self.isolated_filter.filter(obstacle_points, self.planar_pose, corrected)
            except (ValueError, TypeError) as exc:
                self.get_logger().error('孤立点过滤失败，暂停避障扫描: %s' % exc)
                return
            scan.ranges = project_ranges(filtered).tolist()
        self.obstacle_scan_pub.publish(scan)
        self.counts['scan'] += 1


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--duration',type=float,default=0)
    ap.add_argument('--adaptive-ground', action='store_true',
        help='站稳后确认地面变化再重标定；新功能须现场验证，默认关闭')
    ap.add_argument('--filter-isolated-points', action='store_true',
        help='可选：仅过滤/scan_obstacles临时孤立点，原始/scan保留，默认关闭')
    ap.add_argument('--lidar-x',type=float,default=0.,help='需实测：雷达相对机体导航中心的前向距离')
    ap.add_argument('--lidar-y',type=float,default=0.,help='需实测：雷达相对机体导航中心的左向距离')
    args=ap.parse_args()
    rclpy.init()
    n=Inputs(args)
    end=time.monotonic()+args.duration if args.duration>0 else float('inf')
    try:
        while rclpy.ok() and time.monotonic()<end:
            rclpy.spin_once(n,timeout_sec=.5)
    except KeyboardInterrupt:
        pass
    finally:
        print(json.dumps({'counts':n.counts,'calibrated':n.calibration is not None,
                          'sensor_clock_offset_s':n.offset,'motion_interface':False}))
        n.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__=='__main__':
    main()

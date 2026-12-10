#!/usr/bin/env python3
"""Foxy sensor-only Unix socket relay. No subscriptions to motion commands.

Standard sensor_msgs/nav_msgs CDR bytes are checked by the Humble receiver.
The socket is accessible only by its owner and the explicitly mounted container.
"""
import argparse
import json
import os
import socket
import struct
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.serialization import serialize_message
from sensor_msgs.msg import Imu, PointCloud2
from nav_msgs.msg import Odometry

TOPICS = {
    'cloud': ('/utlidar/cloud_livox_mid360', PointCloud2, 0.0),
    'imu': ('/utlidar/imu_livox_mid360', Imu, 0.0),
    'body_odom': ('/dog_odom', Odometry, 0.02),
    'relocation_odom': ('/unitree/slam_relocation/odom', Odometry, 0.0),
}


class Relay(Node):
    def __init__(self, server, flow_file=None, flow_token=None):
        super().__init__('guidebot_foxy_sensor_relay')
        self.server = server
        self.flow_file,self.flow_token=flow_file,flow_token
        self.enabled=True;self.sensor_subscriptions={}
        self.client = None
        self.last = {}
        self.counts = {}
        self.create_timer(0.1, self.accept)
        self.create_timer(.1,self.check_flow)
        for key, (topic, cls, interval) in TOPICS.items():
            self.sensor_subscriptions[key]=self.create_subscription(cls, topic,
                lambda msg, key=key, interval=interval: self.forward(key, interval, msg),
                qos_profile_sensor_data)

    def check_flow(self):
        if self.flow_file is None:return
        try:
            with open(self.flow_file) as stream:data=json.load(stream)
        except (OSError,ValueError):return
        if data.get('token')!=self.flow_token:return
        enabled=data.get('enabled') is True
        if enabled==self.enabled:return
        self.enabled=enabled
        if not enabled:
            for sub in self.sensor_subscriptions.values():self.destroy_subscription(sub)
            self.sensor_subscriptions.clear()
            if self.client is not None:self.client.close();self.client=None
        else:
            self.last.clear()
            for key,(topic,cls,interval) in TOPICS.items():
                self.sensor_subscriptions[key]=self.create_subscription(cls,topic,
                    lambda msg,key=key,interval=interval:self.forward(key,interval,msg),qos_profile_sensor_data)

    def accept(self):
        if not self.enabled or self.client is not None:
            return
        try:
            self.client, _ = self.server.accept()
            # Startup of multiple Nav2 processes can briefly stall the reader.
            # Source/receipt freshness is still checked by the consumer.
            self.client.settimeout(.5)
            self.get_logger().info('Humble sensor consumer connected')
        except BlockingIOError:
            pass

    def forward(self, key, interval, msg):
        if not self.enabled or self.client is None:
            return
        now = time.monotonic()
        if now - self.last.get(key, 0) < interval:
            return
        self.last[key] = now
        payload = serialize_message(msg)
        meta = json.dumps({'topic': key, 'receipt_unix': time.time(),
                           'source_stamp': msg.header.stamp.sec +
                           msg.header.stamp.nanosec*1e-9}).encode()
        packet = struct.pack('!II', len(meta), len(payload)) + meta + payload
        try:
            self.client.sendall(packet)
            self.counts[key] = self.counts.get(key, 0) + 1
        except (OSError, TimeoutError):
            self.client.close()
            self.client = None
            self.get_logger().warn('Consumer disconnected; sensor relay only')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--socket', required=True)
    ap.add_argument('--duration', type=float, default=0)
    ap.add_argument('--flow-file')
    ap.add_argument('--flow-token')
    args = ap.parse_args()
    if bool(args.flow_file)!=bool(args.flow_token):ap.error('flow file and token must be supplied together')
    os.makedirs(os.path.dirname(os.path.abspath(args.socket)), exist_ok=True)
    # Refuse to overwrite an existing socket: no accidental duplicate relay.
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(args.socket)
    os.chmod(args.socket, 0o600)
    server.listen(1)
    server.setblocking(False)
    rclpy.init()
    node = Relay(server,args.flow_file,args.flow_token)
    end = time.monotonic()+args.duration if args.duration > 0 else float('inf')
    try:
        while rclpy.ok() and time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=.05)
    except KeyboardInterrupt:
        pass
    finally:
        print(json.dumps({'forwarded': node.counts, 'motion_interface': False}))
        if node.client:
            node.client.close()
        server.close()
        os.unlink(args.socket)
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Humble receiver for the sensor-only Foxy relay. Preserves source timestamps."""
import argparse
import collections
import json
import socket
import struct
import time

import rclpy
from rclpy.node import Node
from rclpy.serialization import deserialize_message
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2, Imu
from nav_msgs.msg import Odometry

TYPES = {'cloud': PointCloud2, 'imu': Imu,
         'body_odom': Odometry, 'relocation_odom': Odometry}


def receive(sock, length):
    data = bytearray()
    while len(data) < length:
        chunk = sock.recv(length-len(data))
        if not chunk:
            raise EOFError('Sensor relay disconnected')
        data.extend(chunk)
    return bytes(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--socket', required=True)
    ap.add_argument('--duration', type=float, default=0)
    args = ap.parse_args()
    rclpy.init()
    node = Node('guidebot_humble_sensor_receiver')
    pubs = {key: node.create_publisher(cls, '/guidebot/sensors/'+key,
                                      qos_profile_sensor_data)
            for key, cls in TYPES.items()}
    counts = collections.Counter()
    latest = {}
    sock = None
    end = time.monotonic()+args.duration if args.duration > 0 else float('inf')
    def connect():
        candidate = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        candidate.settimeout(3)
        deadline = min(end, time.monotonic()+5)
        while True:
            try:
                candidate.connect(args.socket)
                return candidate
            except (FileNotFoundError, ConnectionRefusedError):
                if time.monotonic() >= deadline:
                    candidate.close()
                    raise
                time.sleep(.1)
    try:
        sock = connect()
        while rclpy.ok() and time.monotonic() < end:
            try:
                meta_len, payload_len = struct.unpack('!II', receive(sock, 8))
                if not 0 < meta_len < 65536 or not 0 < payload_len < 16000000:
                    raise ValueError('Invalid sensor frame size')
                meta = json.loads(receive(sock, meta_len))
                payload = receive(sock, payload_len)
            except (OSError, EOFError):
                # Never reuse a partially received frame after reconnecting.
                sock.close()
                if time.monotonic() >= end:
                    break
                counts['reconnections'] += 1
                node.get_logger().warn('Sensor transport interrupted; reconnecting, stale data will be rejected')
                sock = connect()
                continue
            if not 0 <= time.time()-meta['receipt_unix'] <= .5:
                counts['dropped_stale'] += 1
                continue
            key = meta['topic']
            if key not in TYPES:
                raise ValueError('Unknown sensor type')
            msg = deserialize_message(payload, TYPES[key])
            if isinstance(msg, PointCloud2):
                if len(msg.data) != msg.row_step*msg.height:
                    raise ValueError('PointCloud2 CDR layout mismatch')
            pubs[key].publish(msg)
            counts[key] += 1
            latest[key] = {'frame': msg.header.frame_id,
                           'source_stamp': meta['source_stamp'],
                           'host_receipt_age_s': time.time()-meta['receipt_unix']}
            rclpy.spin_once(node, timeout_sec=0)
    except KeyboardInterrupt:
        pass
    finally:
        print(json.dumps({'received': dict(counts), 'latest': latest,
                          'motion_interface': False}, ensure_ascii=False))
        if sock is not None:
            sock.close()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()

"""One private RViz direction selection; publishes markers and never navigation commands."""
import argparse
import json
import math
from pathlib import Path
import time

import rclpy
from geometry_msgs.msg import PoseStamped
from rclpy.qos import QoSProfile, DurabilityPolicy
from visualization_msgs.msg import Marker, MarkerArray

from audience_points05 import goal_heading
from tour_policy05 import finite_angle


def markers(route, selected, clock):
    result = MarkerArray()
    for index, point in enumerate(route['points']):
        label = Marker()
        label.header.frame_id = 'map'
        label.header.stamp = clock.now().to_msg()
        label.ns, label.id = 'audience_station_names', index
        label.type = Marker.TEXT_VIEW_FACING
        label.action = Marker.ADD
        label.pose.position.x, label.pose.position.y = point['x'], point['y']
        label.pose.position.z = .25
        label.pose.orientation.w = 1.
        label.scale.z = .25
        label.color.a = 1.
        label.color.r, label.color.g = (1., .8) if point['id'] == selected else (.7, .7)
        label.color.b = .15
        label.text = point['id']+('  DRAW HERE' if point['id'] == selected else '')
        result.markers.append(label)
        arrow = Marker()
        arrow.header = label.header
        arrow.ns, arrow.id = 'audience_directions', index
        arrow.type = Marker.ARROW
        arrow.action = Marker.ADD if finite_angle(point.get('audience_yaw')) else Marker.DELETE
        arrow.pose.position.x, arrow.pose.position.y = point['x'], point['y']
        angle = point['audience_yaw'] if finite_angle(point.get('audience_yaw')) else 0.
        arrow.pose.orientation.z, arrow.pose.orientation.w = math.sin(angle/2), math.cos(angle/2)
        arrow.scale.x, arrow.scale.y, arrow.scale.z = .7, .07, .1
        arrow.color.a, arrow.color.g = 1., 1.
        result.markers.append(arrow)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--route', required=True)
    parser.add_argument('--point', required=True)
    parser.add_argument('--cancel', required=True)
    args = parser.parse_args()
    route = json.loads(Path(args.route).read_text())
    if not any(point['id'] == args.point for point in route['points']):
        parser.error('point not found')
    rclpy.init()
    node = rclpy.create_node('guidebot_audience_editor05')
    publisher = node.create_publisher(MarkerArray, '/guidebot/audience_markers05',
        QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    accepted = []
    ready_after = time.monotonic()+1.5
    deadline = time.monotonic()+300.
    started = node.get_clock().now().nanoseconds/1e9

    def receive(message):
        if time.monotonic() < ready_after or accepted:
            return
        try:
            stamp = message.header.stamp.sec+message.header.stamp.nanosec*1e-9
            now = node.get_clock().now().nanoseconds/1e9
            if stamp < started or not -.5 <= now-stamp <= 2.:
                raise ValueError('selection timestamp is stale; draw a new arrow')
            position = [message.pose.position.x, message.pose.position.y]
            quaternion = [message.pose.orientation.x, message.pose.orientation.y,
                          message.pose.orientation.z, message.pose.orientation.w]
            goal_heading(route, args.point, message.header.frame_id, position, quaternion)
            accepted.append(dict(event='selection', point=args.point, frame=message.header.frame_id,
                                 position=position, quaternion=quaternion))
        except ValueError as exc:
            print(json.dumps(dict(event='rejected', message=str(exc))), flush=True)

    subscription = node.create_subscription(PoseStamped, '/guidebot/audience_yaw05', receive, 10)
    timer = node.create_timer(.5, lambda: publisher.publish(markers(route, args.point, node.get_clock())))
    try:
        while rclpy.ok() and time.monotonic() < ready_after:
            rclpy.spin_once(node, timeout_sec=.05)
        if any(name == 'guidebot_tour_nav' for name, namespace in node.get_node_names_and_namespaces()):
            raise RuntimeError('stop the navigation tour before editing audience directions')
        print(json.dumps(dict(event='ready', message='Ready: select 2D Goal Pose in the dedicated audience RViz and draw near '+args.point)), flush=True)
        while rclpy.ok() and not accepted and not Path(args.cancel).exists() and time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=.05)
        if accepted:
            print(json.dumps(accepted[0]), flush=True)
    finally:
        timer.cancel()
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()

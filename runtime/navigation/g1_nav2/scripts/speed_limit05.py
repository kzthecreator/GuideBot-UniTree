"""Session-scoped Nav2 limit. Never generates a velocity command."""
import argparse
import json
from pathlib import Path
import time

from tour_motion05 import TRAVEL_SPEED_MPS


class SessionSpeedLimit:
    def __init__(self,node,limit=TRAVEL_SPEED_MPS,message_factory=None,clock=time.monotonic):
        if not .3<=limit<=.8:raise ValueError('unsupported session speed limit')
        if node.get_publishers_info_by_topic('/speed_limit'):
            raise RuntimeError('another speed-limit publisher exists; refusing to replace it')
        if message_factory is None:
            from nav2_msgs.msg import SpeedLimit
            message_factory=SpeedLimit
        self.node=node;self.limit=limit;self.factory=message_factory;self.clock=clock
        self.publisher=node.create_publisher(message_factory,'/speed_limit',10)
        self.active=False;self.last_sent=-float('inf')

    def publish(self,value):
        message=self.factory();message.header.stamp=self.node.get_clock().now().to_msg()
        message.percentage=False;message.speed_limit=float(value)
        self.publisher.publish(message);self.last_sent=self.clock()

    def start(self,spin_once,stopped=lambda:False):
        deadline=self.clock()+3.
        while self.publisher.get_subscription_count()<1:
            if stopped():raise RuntimeError('operator stopped before speed limiter ready')
            if self.clock()>=deadline:raise RuntimeError('Nav2 speed-limit subscriber unavailable')
            spin_once()
        if stopped():raise RuntimeError('operator stopped before speed limiter ready')
        self.active=True;self.publish(self.limit)

    def tick(self):
        if self.active and self.clock()-self.last_sent>=.5:self.publish(self.limit)

    def reset(self,spin_once):
        if not self.active:return
        self.active=False
        for _ in range(3):
            self.publish(0.)
            spin_once()


def reset_needed(state,run):
    return state.get('run')==run and state.get('speed_limit05_active') is True


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reset',action='store_true',required=True)
    parser.add_argument('--status',required=True);parser.add_argument('--run-tag',required=True)
    args=parser.parse_args();path=Path(args.status)
    try:state=json.loads(path.read_text())
    except (OSError,ValueError):return
    if not reset_needed(state,args.run_tag):return
    import rclpy
    from nav2_msgs.msg import SpeedLimit
    rclpy.init();node=rclpy.create_node('guidebot_speed_reset05')
    try:
        foreign=[p for p in node.get_publishers_info_by_topic('/speed_limit')
                 if p.node_name not in ('guidebot_tour_nav','guidebot_speed_reset05')]
        if foreign:raise RuntimeError('foreign speed-limit publisher; reset skipped')
        publisher=node.create_publisher(SpeedLimit,'/speed_limit',10)
        deadline=time.monotonic()+2.
        while publisher.get_subscription_count()<1 and time.monotonic()<deadline:
            rclpy.spin_once(node,timeout_sec=.05)
        if publisher.get_subscription_count()<1:raise RuntimeError('speed-limit reset subscriber unavailable')
        for _ in range(3):
            message=SpeedLimit();message.header.stamp=node.get_clock().now().to_msg()
            message.percentage=False;message.speed_limit=0.
            publisher.publish(message);rclpy.spin_once(node,timeout_sec=.1)
        current=json.loads(path.read_text())
        if reset_needed(current,args.run_tag):
            current.update(speed_limit05_active=False,speed_limit05_restored=True)
            temporary=path.with_name(path.name+'.speed05.tmp')
            temporary.write_text(json.dumps(current));temporary.replace(path)
        print('05 session speed limit cleared; no velocity command sent',flush=True)
    finally:
        node.destroy_node();rclpy.shutdown()

if __name__=='__main__':main()

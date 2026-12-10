"""Real Inputs node with a blocking idle wait; no pipeline/model state changes."""
import sys
from types import SimpleNamespace
sys.path.insert(0,'/work/scripts')
import mapping_inputs as source
source.rclpy.init()
node=source.Inputs(SimpleNamespace(adaptive_ground=False,filter_isolated_points=False,lidar_x=0.,lidar_y=0.))
try:
 while source.rclpy.ok():source.rclpy.spin_once(node,timeout_sec=.5)
except KeyboardInterrupt:pass
finally:
 node.destroy_node()
 if source.rclpy.ok():source.rclpy.shutdown()

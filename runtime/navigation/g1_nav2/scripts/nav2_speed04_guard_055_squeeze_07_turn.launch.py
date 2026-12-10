"""Navigation + final velocity guard (squeeze 07_turn, higher approach floor).

Byte-identical node wiring to squeeze 06_speed (holdpath BT, half_width 0.32,
velocity_guard_turn4.py); only the params file changes to
nav2_speed04_guard_055_squeeze_07_turn.yaml, which raises the guard gait floor
from 0.2 to 0.3 m/s. MPPI/smoother ceilings, obstacle bands, costmaps, AMCL and
the BT are untouched. No hardware bridge here; the faster turn is the tour
runner's host_velocity_bridge_turn4.py, not this launch.
"""
from launch import LaunchDescription
from launch.actions import ExecuteProcess,DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
import os


def generate_launch_description():
    params = ['/work/config/nav2_speed04_guard_055_squeeze_07_turn.yaml']
    if os.environ.get('GUIDEBOT_ISOLATED_FILTER') == '1':
        params.append('/work/config/isolated_point_filter.yaml')
    specs = [
        ('nav2_controller', 'controller_server', [('cmd_vel', '/guidebot/nav2/raw_cmd_vel')]),
        ('nav2_smoother', 'smoother_server', []),
        ('nav2_planner', 'planner_server', []),
        ('nav2_behaviors', 'behavior_server', [('cmd_vel', '/guidebot/nav2/raw_cmd_vel')]),
        ('nav2_bt_navigator', 'bt_navigator', []),
        ('nav2_velocity_smoother', 'velocity_smoother', [
            ('cmd_vel', '/guidebot/nav2/raw_cmd_vel'),
            ('cmd_vel_smoothed', '/guidebot/nav2/cmd_vel')])]
    nodes = [Node(package=package, executable=name, name=name,
                  parameters=params, remappings=remaps, output='screen')
             for package, name, remaps in specs]
    nodes.append(Node(package='nav2_lifecycle_manager', executable='lifecycle_manager',
        name='lifecycle_manager_navigation_guard', parameters=[
            {'autostart': True, 'use_sim_time': False, 'node_names': [name for _, name, _ in specs]}],
        output='screen'))
    nodes.append(ExecuteProcess(
        cmd=['python3', '/work/scripts/velocity_guard_turn4.py',
             '--ros-args', '--params-file', params[0]],
        name='velocity_guard', output='screen', condition=IfCondition(LaunchConfiguration('guard'))))
    return LaunchDescription([DeclareLaunchArgument('guard',default_value='true')]+nodes)

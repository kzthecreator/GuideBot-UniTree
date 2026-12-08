"""Load a saved map; AMCL waits for an operator-provided initial pose.

2026-12-01 新文件: 与 nav2_localization.launch.py 相同, 仅参数文件换成
nav2_preview_amcl.yaml (AMCL 长走廊漂移实验变体: 更多射线 + 开 recovery_alpha).
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    params = '/work/config/nav2_preview_amcl.yaml'
    return LaunchDescription([
        DeclareLaunchArgument('map', description='Saved occupancy YAML under /work/maps'),
        Node(package='nav2_map_server', executable='map_server', name='map_server',
             parameters=[params, {'yaml_filename': LaunchConfiguration('map'), 'use_sim_time': False}],
             output='screen'),
        Node(package='nav2_amcl', executable='amcl', name='amcl', parameters=[params], output='screen'),
        Node(package='nav2_lifecycle_manager', executable='lifecycle_manager',
             name='lifecycle_manager_localization_preview', parameters=[{
                 'autostart': True, 'use_sim_time': False, 'node_names': ['map_server', 'amcl']}],
             output='screen')])

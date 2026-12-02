"""Run the installed local ROS graph with the selected GuideBot interpreter."""
from launch import LaunchDescription, LaunchService
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from pathlib import Path


def main():
    source = Path(__file__).resolve().parent/'launch/guidebot.launch.py'
    service = LaunchService()
    service.include_launch_description(LaunchDescription([IncludeLaunchDescription(PythonLaunchDescriptionSource(str(source)))]))
    return service.run()


if __name__ == '__main__':
    raise SystemExit(main())

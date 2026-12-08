#!/usr/bin/env bash
# 统一的 ROS2 / Unitree DDS 环境。
# 用法：source ~/GuideBot/env.sh
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  echo "请用 source 运行：source ~/GuideBot/env.sh" >&2
  exit 2
fi
source /opt/ros/foxy/setup.bash
source /home/unitree/unitree_ros2/cyclonedds_ws/install/setup.bash
export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp
export CYCLONEDDS_URI='<CycloneDDS><Domain><General><Interfaces><NetworkInterface name="eth0" priority="default" multicast="default" /></Interfaces></General></Domain></CycloneDDS>'
echo "[env] ROS2 Foxy + Unitree DDS (eth0) 已就绪"

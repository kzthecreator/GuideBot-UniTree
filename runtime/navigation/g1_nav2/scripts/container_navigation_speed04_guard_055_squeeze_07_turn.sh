#!/usr/bin/env bash
# 2026-11-29 新文件: 055 栈 squeeze 07_turn 变体. 与 06_speed (holdpath 行为树,
# half_width 0.32, 全局 0.85/2.0, 局部 0.45, 0.8m/s 包络) 的区别只有参数文件
# nav2_speed04_guard_055_squeeze_07_turn.yaml: guard gait_floor_speed 0.2->0.3,
# 其余速度包络/避障带/代价地图不变. 仍然没有硬件桥.
set -eo pipefail
source /opt/ros/humble/setup.bash
# The retained supervisor owns all children; it never creates a hardware bridge.
exec python3 /work/scripts/navigation_standby.py --socket "$1" --map "$2" \
  --flow-file "$3" --token "$4"

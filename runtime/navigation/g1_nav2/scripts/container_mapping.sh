#!/usr/bin/env bash
set -eo pipefail
source /opt/ros/humble/setup.bash
pids=()
cleanup() {
  if ((${#pids[@]})); then
    kill -TERM "${pids[@]}" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM
python3 /work/scripts/container_sensor_bridge.py --socket "$1" > /work/logs/mapping_receiver.log 2>&1 &
pids+=("$!")
python3 /work/scripts/mapping_inputs.py > /work/logs/mapping_inputs.log 2>&1 &
pids+=("$!")
ros2 launch slam_toolbox online_async_launch.py use_sim_time:=false slam_params_file:=/work/config/slam.yaml > /work/logs/slam_mapping.log 2>&1 &
pids+=("$!")
echo '建图进程已启动；尚未确认地图输出。日志位于 nav2_work/logs。此入口没有机器人运动控制。'
wait -n "${pids[@]}"
echo '建图组件已退出，请检查 nav2_work/logs。' >&2
exit 1

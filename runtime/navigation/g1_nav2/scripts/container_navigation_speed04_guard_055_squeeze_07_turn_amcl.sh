#!/usr/bin/env bash
set -eo pipefail
source /opt/ros/humble/setup.bash
pids=()
cleanup() {
  kill -TERM "${pids[@]}" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM
python3 /work/scripts/container_sensor_bridge.py --socket "$1" > /work/logs/nav_guard_receiver.log 2>&1 &
pids+=("$!")
input_args=()
if [[ "${GUIDEBOT_ISOLATED_FILTER:-0}" == 1 ]]; then
  input_args+=(--filter-isolated-points)
fi
python3 /work/scripts/mapping_inputs.py "${input_args[@]}" > /work/logs/nav_guard_inputs.log 2>&1 &
pids+=("$!")
ros2 launch /work/scripts/nav2_localization_amcl.launch.py map:="$2" > /work/logs/nav_guard_localization.log 2>&1 &
pids+=("$!")
python3 /work/scripts/maintain_motion_localization.py --max-age 2.0 > /work/logs/nav_guard_motion_updates.log 2>&1 &
pids+=("$!")
ros2 launch /work/scripts/nav2_speed04_guard_055_squeeze_07_turn.launch.py > /work/logs/nav_guard_stack.log 2>&1 &
pids+=("$!")
python3 /work/scripts/capture_preview_goal.py --continuous --duration 0 > /work/logs/capture_guard_goal.log 2>&1 &
pids+=("$!")
echo '导航+速度防护预览已启动。AMCL等待地图初始位置；此入口没有硬件桥。'
wait -n "${pids[@]}"
echo '预览组件已退出，请查看 nav2_work/logs/nav_guard_*.log。' >&2
exit 1

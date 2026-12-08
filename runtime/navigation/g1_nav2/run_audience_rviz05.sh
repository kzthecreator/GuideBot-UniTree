#!/usr/bin/env bash
set -eo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ -z "${DISPLAY:-}" ]]; then
  echo '请在 ssh -XC 图形终端运行，或在已有 RViz 打开 /work/config/audience_points05.rviz。' >&2
  exit 2
fi
auth_file="$ROOT/runtime/audience_rviz_auth_$$"
touch "$auth_file"
chmod 600 "$auth_file"
trap 'rm -f -- "$auth_file"' EXIT
xauth nlist "$DISPLAY" | sed 's/^..../ffff/' | xauth -f "$auth_file" nmerge -
docker exec -e DISPLAY="$DISPLAY" \
  -e XAUTHORITY="/work/runtime/$(basename "$auth_file")" \
  -e QT_X11_NO_MITSHM=1 -e LIBGL_ALWAYS_SOFTWARE=1 -e LP_NUM_THREADS=2 \
  -e QT_AUTO_SCREEN_SCALE_FACTOR=0 -e QT_ENABLE_HIGHDPI_SCALING=0 -e QT_SCALE_FACTOR=1 \
  guidebot-nav-guard /bin/bash -c \
  'source /opt/ros/humble/setup.bash; exec rviz2 -d /work/config/audience_points05.rviz --ros-args -r __node:=guidebot_audience_rviz05 -r /goal_pose:=/guidebot/audience_yaw05'

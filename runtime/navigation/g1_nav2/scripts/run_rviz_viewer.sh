#!/usr/bin/env bash
# A per-user viewer, independent of the navigation container's checkout/UID.
set -eo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -z "${DISPLAY:-}" ]]; then
  echo 'DISPLAY为空：请先通过ssh -X（Windows）或ssh -Y（Mac/XQuartz）启用X11转发。' >&2; exit 2
fi
viewer="${GUIDEBOT_RVIZ_CONTAINER:-guidebot-rviz-$(id -u)-${DISPLAY//[^a-zA-Z0-9]/_}}"
if [[ "$(docker inspect --format '{{.State.Running}}' "$viewer" 2>/dev/null || true)" == true ]]; then
  echo '当前用户的RViz监控容器已运行。'; exit 0
fi
auth_file="$(mktemp /tmp/guidebot-rviz-auth-XXXXXX)"
trap 'rm -f -- "$auth_file"' EXIT
chmod 600 "$auth_file"
entries="$(xauth nlist "$DISPLAY")"
if [[ -z "$entries" ]]; then
  echo '当前显示器没有可导出的X11认证记录；请从已登录的桌面重试。' >&2; exit 2
fi
printf '%s\n' "$entries" | sed 's/^..../ffff/' | xauth -f "$auth_file" nmerge -
docker run --rm --pull=never --name "$viewer" --network host \
  --user "$(id -u):$(id -g)" --entrypoint /bin/bash \
  -e DISPLAY="$DISPLAY" -e XAUTHORITY=/tmp/guidebot-rviz.xauth \
  -e ROS_DOMAIN_ID=42 -e ROS_LOCALHOST_ONLY=0 \
  -e CYCLONEDDS_URI=file:///work/config/cyclone_preview.xml \
  -e HOME=/tmp/guidebot-home -e XDG_RUNTIME_DIR=/tmp/guidebot-runtime \
  -e ROS_LOG_DIR=/tmp/guidebot_ros_log -e OPENBLAS_NUM_THREADS=1 \
  -e QT_X11_NO_MITSHM=1 -e LIBGL_ALWAYS_SOFTWARE=1 -e LIBGL_ALWAYS_INDIRECT=1 -e LP_NUM_THREADS=2 \
  -e QT_AUTO_SCREEN_SCALE_FACTOR=0 -e QT_ENABLE_HIGHDPI_SCALING=0 -e QT_SCALE_FACTOR=1 \
  -v "$auth_file:/tmp/guidebot-rviz.xauth:ro" \
  -v /tmp/.X11-unix:/tmp/.X11-unix:ro -v "$ROOT/config:/work/config:ro" \
  -v "$ROOT/../../../test/tools/navigation/probe_glx.py:/work/probe_glx.py:ro" \
  guidebot-nav2:humble -c \
  'set -e; source /opt/ros/humble/setup.bash; mkdir -p "$HOME" "$XDG_RUNTIME_DIR"; chmod 700 "$XDG_RUNTIME_DIR"; python3 /work/probe_glx.py --require-rviz; exec rviz2 -d /work/config/navigation_preview.rviz'

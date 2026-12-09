#!/usr/bin/env bash
# 2026-11-29 新文件: 055 栈 squeeze 07_turn 变体入口. 容器入口为
# container_navigation_speed04_guard_055_squeeze_07_turn.sh, 与 06_speed 的
# 差别只有 guard gait_floor_speed 0.2->0.3; 0.8m/s 速度包络、避障带
# 0.32/0.55/2.2、代价地图 0.85/2.0、holdpath 行为树、AMCL 全部相同. 从不由
# 本入口启动硬件速度桥 (导览脚本用 turn4 桥 --max-forward .8 --turn-floor .8).
set -eo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$ROOT/../env.sh"
mkdir -p "$ROOT/runtime" "$ROOT/logs"
action="${1:-start}"
container=guidebot-nav-guard
case "$action" in
  start)
    map_name="${2:-lab_20261125}"
    if [[ ! "$map_name" =~ ^[a-zA-Z0-9_-]+$ || ! -f "$ROOT/maps/$map_name.yaml" ]]; then
      echo '请提供 maps/ 下已存在的地图名（不含.yaml）' >&2; exit 2
    fi
    for existing in guidebot-mapping guidebot-nav-preview guidebot-nav-preview-04 "$container"; do
      if docker inspect "$existing" >/dev/null 2>&1; then
        echo "已有 $existing，请先停止。" >&2; exit 1
      fi
    done
    SENSOR_SOCKET="$ROOT/runtime/guard_$$.sock"
    /usr/bin/python3 "$ROOT/scripts/host_sensor_bridge.py" --socket "$SENSOR_SOCKET" > "$ROOT/logs/host_nav_guard.log" 2>&1 &
    relay_pid=$!
    cleanup() {
      docker stop -t 3 "$container" >/dev/null 2>&1 || true
      kill "$relay_pid" 2>/dev/null || true
      wait "$relay_pid" 2>/dev/null || true
    }
    trap cleanup EXIT
    trap 'exit 130' INT TERM
    docker run --rm --name "$container" --network host \
      --user "$(id -u):$(id -g)" --entrypoint /bin/bash \
      -e ROS_DOMAIN_ID=42 -e ROS_LOCALHOST_ONLY=0 \
      -e CYCLONEDDS_URI=file:///work/config/cyclone_preview.xml \
      -e ROS_LOG_DIR=/tmp/guidebot_ros_log -e OPENBLAS_NUM_THREADS=1 \
      -e GUIDEBOT_ISOLATED_FILTER=0 \
      -v "$ROOT/scripts:/work/scripts:ro" \
      -v "$ROOT/config:/work/config:ro" -v "$ROOT/runtime:/work/runtime:rw" \
      -v "$ROOT/routes:/work/routes:ro" -v "$ROOT/logs:/work/logs:rw" -v "$ROOT/maps:/work/maps:ro" \
      -v "$(readlink -f -- "$ROOT/../../../test/tools/navigation"):/test/tools/navigation:ro" \
      guidebot-nav2:humble /work/scripts/container_navigation_speed04_guard_055_squeeze_07_turn.sh \
      "/work/runtime/$(basename "$SENSOR_SOCKET")" "/work/maps/$map_name.yaml"
    ;;
  rviz)
    if [[ -z "${DISPLAY:-}" ]]; then
      echo '未找到图形桌面。请先连接NoMachine桌面，或配置SSH X11转发。' >&2; exit 2
    fi
    auth_file="$ROOT/runtime/rviz_guard_auth_$$"
    touch "$auth_file"; chmod 600 "$auth_file"
    trap 'rm -f -- "$auth_file"' EXIT
    xauth nlist "$DISPLAY" | sed 's/^..../ffff/' | xauth -f "$auth_file" nmerge -
    docker exec -e DISPLAY="$DISPLAY" \
      -e XAUTHORITY="/work/runtime/$(basename "$auth_file")" \
      -e QT_X11_NO_MITSHM=1 -e LIBGL_ALWAYS_SOFTWARE=1 -e LP_NUM_THREADS=2 \
      -e QT_AUTO_SCREEN_SCALE_FACTOR=0 -e QT_ENABLE_HIGHDPI_SCALING=0 -e QT_SCALE_FACTOR=1 \
      "$container" /bin/bash -c \
      'source /opt/ros/humble/setup.bash; exec rviz2 -d "$1"' bash /work/config/navigation_preview.rviz
    ;;
  stop)
    docker stop -t 3 "$container"
    ;;
  *)
    echo "用法: $0 {start [map]|rviz|stop}" >&2; exit 2 ;;
esac

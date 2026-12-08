#!/usr/bin/env bash
# Manual mapping only. Never starts a hardware velocity bridge.
set -eo pipefail
REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)"
ROOT="$REPO/runtime/navigation/g1_nav2"
container=guidebot-mapping
action="${1:-help}"
usage() {
  echo "用法: bash $0 {start|rviz|save 新地图名|stop}"
}
case "$action" in
  help|-h|--help) usage; exit 0 ;;
  start|rviz|save|stop) ;;
  *) usage >&2; exit 2 ;;
esac
mkdir -p "$ROOT/runtime" "$ROOT/logs" "$ROOT/maps"
running() {
  [[ "$(docker inspect --format '{{.State.Running}}' "$1" 2>/dev/null)" == true ]]
}
case "$action" in
  start)
    docker info >/dev/null
    for existing in guidebot-mapping guidebot-nav-guard guidebot-nav-preview guidebot-nav-preview-04; do
      if docker inspect "$existing" >/dev/null 2>&1; then
        echo "已有 $existing。先确认导览结束、机器人停稳，再停止原容器。" >&2
        exit 1
      fi
    done
    source "$ROOT/../env.sh"
    SENSOR_SOCKET="$ROOT/runtime/mapping_$$.sock"
    session="mapping_$$"
    relay_pid=''
    cleanup() {
      # Do not stop a different session if docker run failed on a name race.
      if [[ "$(docker inspect --format '{{index .Config.Labels "guidebot.mapping_session"}}' "$container" 2>/dev/null)" == "$session" ]]; then
        docker stop -t 3 "$container" >/dev/null 2>&1 || true
      fi
      if [[ -n "$relay_pid" ]]; then
        kill "$relay_pid" 2>/dev/null || true
        wait "$relay_pid" 2>/dev/null || true
      fi
    }
    trap cleanup EXIT
    trap 'exit 130' INT TERM
    /usr/bin/python3 "$ROOT/scripts/host_sensor_bridge.py" --socket "$SENSOR_SOCKET" >"$ROOT/logs/host_mapping.log" 2>&1 &
    relay_pid=$!
    docker run --rm --name "$container" --network host \
      --label "guidebot.mapping_session=$session" \
      --user "$(id -u):$(id -g)" --entrypoint /bin/bash \
      -e ROS_DOMAIN_ID=42 -e ROS_LOCALHOST_ONLY=0 \
      -e CYCLONEDDS_URI=file:///work/config/cyclone_preview.xml \
      -e ROS_LOG_DIR=/tmp/guidebot_ros_log -e OPENBLAS_NUM_THREADS=1 \
      -v "$ROOT/scripts:/work/scripts:ro" \
      -v "$ROOT/config:/work/config:ro" -v "$ROOT/runtime:/work/runtime:rw" \
      -v "$ROOT/routes:/work/routes:ro" -v "$ROOT/maps:/work/maps:rw" \
      -v "$ROOT/logs:/work/logs:rw" \
      -v "$(readlink -f -- "$ROOT/../../../test/tools/navigation"):/test/tools/navigation:ro" \
      guidebot-nav2:humble /work/scripts/container_mapping.sh \
      "/work/runtime/$(basename "$SENSOR_SOCKET")"
    ;;
  save)
    map_name="${2:-}"
    if [[ ! "$map_name" =~ ^[a-zA-Z0-9_-]+$ ]]; then
      echo '请指定新地图名，仅字母/数字/下划线/短横线，例如 competition_20261130。' >&2
      exit 2
    fi
    if [[ -e "$ROOT/maps/$map_name.yaml" || -e "$ROOT/maps/$map_name.pgm" ]]; then
      echo '同名地图已存在，拒绝覆盖；请使用另一个地图名。' >&2
      exit 2
    fi
    if ! running "$container"; then echo '建图容器未运行。' >&2; exit 1; fi
    docker exec "$container" /bin/bash -c \
      'source /opt/ros/humble/setup.bash; exec ros2 run nav2_map_server map_saver_cli -f "/work/maps/$1" --ros-args -p save_map_timeout:=10.0' bash "$map_name"
    test -s "$ROOT/maps/$map_name.yaml" && test -s "$ROOT/maps/$map_name.pgm"
    echo "已保存 maps/$map_name.yaml 和 maps/$map_name.pgm；确认场地完整后再停止建图。"
    ;;
  rviz)
    if [[ -z "${DISPLAY:-}" ]]; then echo '请从电脑 WSL 用 ssh -XC 登录后打开 RViz。' >&2; exit 2; fi
    if ! running "$container"; then echo '先在窗口一启动 mapping.sh start。' >&2; exit 1; fi
    auth_file="$ROOT/runtime/rviz_mapping_auth_$$"
    touch "$auth_file"; chmod 600 "$auth_file"
    trap 'rm -f -- "$auth_file"' EXIT
    xauth nlist "$DISPLAY" | sed 's/^..../ffff/' | xauth -f "$auth_file" nmerge -
    docker exec -e DISPLAY="$DISPLAY" \
      -e XAUTHORITY="/work/runtime/$(basename "$auth_file")" \
      -e QT_X11_NO_MITSHM=1 -e LIBGL_ALWAYS_SOFTWARE=1 -e LP_NUM_THREADS=2 \
      -e QT_AUTO_SCREEN_SCALE_FACTOR=0 -e QT_ENABLE_HIGHDPI_SCALING=0 -e QT_SCALE_FACTOR=1 \
      "$container" /bin/bash -c \
      'source /opt/ros/humble/setup.bash; exec rviz2 -d /work/config/mapping_competition.rviz'
    ;;
  stop) docker stop -t 3 "$container" ;;
esac

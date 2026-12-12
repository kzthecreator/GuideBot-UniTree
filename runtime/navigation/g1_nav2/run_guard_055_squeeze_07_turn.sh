#!/usr/bin/env bash
# 2026-11-29 新文件: 055 栈 squeeze 07_turn 变体入口. 容器入口为
# container_navigation_speed04_guard_055_squeeze_07_turn.sh, 与 06_speed 的
# 差别只有 guard gait_floor_speed 0.2->0.3; 0.8m/s 速度包络、避障带
# 0.32/0.55/2.2、代价地图 0.85/2.0、holdpath 行为树、AMCL 全部相同. 从不由
# 本入口启动硬件速度桥 (导览脚本用 turn4 桥 --max-forward .8 --turn-floor .8).
set -eo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$ROOT/../env.sh"
# Limit the host Python relay too, not just the container's OpenBLAS pool.
export OPENBLAS_NUM_THREADS=1 OMP_WAIT_POLICY=PASSIVE GOMP_SPINCOUNT=0
mkdir -p "$ROOT/runtime" "$ROOT/logs"
action="${1:-start}"
container=guidebot-nav-guard
case "$action" in
  start)
    if [[ -z "${GUIDEBOT_NAVIGATION_LEG:-}" && -e /tmp/guidebot-competition-navigation.lock ]] &&
        ! (flock -n 9) 9</tmp/guidebot-competition-navigation.lock; then
      echo '正式任务持有导航；站定期间不允许手动重启导航栈。请先停止main.py。' >&2; exit 1
    fi
    map_name="${2:-lab_20261125}"
    if [[ ! "$map_name" =~ ^[a-zA-Z0-9_-]+$ || ! -f "$ROOT/maps/$map_name.yaml" ]]; then
      printf '当前 maps/ 下找不到地图 %s。可用地图名如下。\n' "$map_name" >&2
      for map_file in "$ROOT"/maps/*.yaml; do
        [[ -f "$map_file" ]] || continue
        map_file="${map_file##*/}"
        printf '  %s\n' "${map_file%.yaml}" >&2
      done
      exit 2
    fi
    for existing in guidebot-mapping guidebot-nav-preview guidebot-nav-preview-04 "$container"; do
      if docker inspect "$existing" >/dev/null 2>&1; then
        echo "已有 $existing，请先停止。" >&2; exit 1
      fi
    done
    SENSOR_SOCKET="$ROOT/runtime/guard_$$.sock"
    FLOW_FILE="$ROOT/runtime/guard_$$.flow.json"
    FLOW_TOKEN="$(/usr/bin/python3 -c 'import uuid; print(uuid.uuid4().hex)')"
    /usr/bin/python3 "$ROOT/scripts/host_sensor_bridge.py" --socket "$SENSOR_SOCKET" --flow-file "$FLOW_FILE" --flow-token "$FLOW_TOKEN" > "$ROOT/logs/host_nav_guard.log" 2>&1 &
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
      "/work/runtime/$(basename "$SENSOR_SOCKET")" "/work/maps/$map_name.yaml" \
      "/work/runtime/$(basename "$FLOW_FILE")" "$FLOW_TOKEN"
    ;;
  rviz)
    exec bash "$ROOT/scripts/run_rviz_viewer.sh"
    ;;
  stop)
    docker stop -t 3 "$container"
    ;;
  *)
    echo "用法: $0 {start [map]|rviz|stop}" >&2; exit 2 ;;
esac

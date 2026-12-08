#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PYTHON=/home/lxy/.conda/envs/GuideBot/bin/python
NAV=/home/lxy/GuideBot-UniTree_navigation_test_20261202/runtime/navigation/g1_nav2
cd "$ROOT"
echo 'GuideBot 集成版 05 修订：缓行上限0.4m/s；出发unknown门槛8%；唤醒0.005／增益1.8。'
interrupt_mode=wake
case "${1:-}" in
  --check) exec "$PYTHON" test/tools/tour/check_full_tour.py ;;
  --terminal-interrupt) interrupt_mode=terminal ;;
  '') ;;
  *) echo '用法: start_full_tour.sh [--check|--terminal-interrupt]' >&2; exit 2 ;;
esac
mkdir -p "$HOME/.local/state/guidebot"
exec 9>"$HOME/.local/state/guidebot/full-tour-launch.lock"
if ! flock -n 9; then
  echo '已有导览启动入口正在运行，请先退出旧会话。尚未启动新ROS或硬件。' >&2
  exit 2
fi
"$PYTHON" test/tools/tour/check_session_conflicts.py
# Authentication and file checks finish before the operator authorizes hardware.
"$PYTHON" test/tools/tour/check_full_tour.py
nav_pid=''
cleanup() {
  if [[ -n "$nav_pid" ]] && kill -0 "$nav_pid" 2>/dev/null; then
    kill -TERM "$nav_pid" 2>/dev/null || true
    wait "$nav_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM
if ! docker inspect guidebot-nav-guard >/dev/null 2>&1; then
  mkdir -p "$HOME/.local/state/guidebot"
  bash "$NAV/run_guard_055_squeeze_07_turn.sh" start lab_20261130 > "$HOME/.local/state/guidebot/integrated-nav-stack.log" 2>&1 &
  nav_pid=$!
  for attempt in $(seq 1 60); do
    if ! kill -0 "$nav_pid" 2>/dev/null; then
      echo '导航栈启动失败，请查看 ~/.local/state/guidebot/integrated-nav-stack.log' >&2
      exit 2
    fi
    if docker exec guidebot-nav-guard test -f /tmp/navigation_ready >/dev/null 2>&1; then break; fi
    # The runner performs its own telemetry and localization readiness checks.
    if [[ "$attempt" -ge 8 ]] && docker inspect guidebot-nav-guard >/dev/null 2>&1; then break; fi
    sleep 1
  done
else
  mounts="$(docker inspect guidebot-nav-guard --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{println}}{{end}}')"
  if ! grep -Fq "$NAV/scripts -> /work/scripts" <<< "$mounts"; then
    echo '现有导航容器挂载不匹配，未启动硬件。请先检查现有导航会话。' >&2
    exit 2
  fi
fi
printf '%s\n' '先确认地图定位正确、现场允许行走。Enter出发前往第一点；到点转向后才开始讲解与手势。'
if [[ "$interrupt_mode" == wake ]]; then
  echo '到点后说“小创小创”或按回车打断，看到“正在听”后提问；stop 回车停止。'
else
  echo '本轮仅按回车打断提问，看到“正在听”后开口；stop 回车停止。'
fi
"$PYTHON" main.py --service tour --voice-provider doubao \
  --tour-navigation developer/tour/integrated.robot.json --gesture-backend unitree --tour-voice-interrupt "$interrupt_mode"

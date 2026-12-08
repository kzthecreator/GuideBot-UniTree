#!/usr/bin/env bash
# 首次安装：把 env.sh 放到仓库上一级（脚本用 $ROOT/../env.sh 引用），加执行权限，
# 并在镜像缺失时构建 guidebot-nav2:humble。在仓库根目录运行：bash setup.sh
set -eo pipefail
REPO="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)"
ROOT="$REPO/runtime/navigation/g1_nav2"
cd "$ROOT"

test -f "$ROOT/../env.sh"
echo "[setup] 使用导航独立环境，不覆盖系统或队友的环境脚本"

chmod +x "$ROOT"/*.sh "$ROOT"/scripts/*.sh "$REPO"/test/tools/navigation/*.sh 2>/dev/null || true
echo "[setup] 已加执行权限"

if docker image inspect guidebot-nav2:humble >/dev/null 2>&1; then
  echo "[setup] 镜像 guidebot-nav2:humble 已存在"
else
  echo "[setup] 构建镜像 guidebot-nav2:humble（首次较慢）..."
  docker build -t guidebot-nav2:humble "$ROOT"
fi

echo "[setup] 完成。下一步：按 README 第 3 节启动导航栈并 2D Pose Estimate 定位。"

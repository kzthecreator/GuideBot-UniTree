#!/usr/bin/env bash
set -euo pipefail
repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)"
python_bin="${GUIDEBOT_PYTHON:-$HOME/.conda/envs/GuideBot-timestamps-gpu/bin/python}"
version="${1:-current}"
if (( $# )); then shift; fi
case "$version" in
  new|current) tour_config="$repo_dir/developer/tour" ;;
  original) echo '原StepFun导览已移除；请直接运行 bash test/tools/tour/run.sh。' >&2; exit 2 ;;
  --check) exec "$python_bin" "$repo_dir/test/tools/tour/prepare_versions.py" --check ;;
  *) echo 'Usage: bash test/tools/tour/run_version.sh [current|--check]' >&2; exit 2 ;;
esac
cd -- "$repo_dir"
echo "导览版本：$version；选择起播点位并回车后启动，stop 回车退出。"
exec "$python_bin" main.py --service tour --voice-provider doubao --gesture-backend unitree --tour-config "$tour_config" "$@"

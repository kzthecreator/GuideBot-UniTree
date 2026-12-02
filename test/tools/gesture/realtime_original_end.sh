#!/usr/bin/env bash
# Isolated experiment. Default main.py behavior and action registry stay unchanged.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../.."
export GUIDEBOT_GESTURE_EXPERIMENT=original-end
exec /home/kwx/.conda/envs/GuideBot-timestamps-gpu/bin/python main.py --service conversation --gesture-backend unitree "$@"

"""Measure fully inactive retained nodes, with stateless helpers actually stopped."""
import argparse
from pathlib import Path
import subprocess
import sys
p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--audio',required=True);a=p.parse_args();root=Path(__file__).parent

def command(op):subprocess.run([sys.executable,str(root/'nav_command.py'),'--state',a.state,op],check=True)
command('pause_nav');command('pause_localization');command('stop_sensors');command('stop_helpers')
subprocess.run([sys.executable,str(root/'run_audio_matrix.py'),'--state',a.state,'--label','deep-sleep-asr','--audio',a.audio,'--seconds','45','--asr'],check=True)
# Helpers are stateless and do not touch hardware; start them in the same isolated domain.
subprocess.run(['docker','exec','-d','-e','ROS_LOCALHOST_ONLY=0','-e','ROS_LOG_DIR=/study/nav-logs/ros','guidebot-resource-study','bash','-c',
 'source /opt/ros/humble/setup.bash; python3 /work/scripts/maintain_motion_localization.py > /study/nav-logs/deep-updates.log 2>&1 & exec python3 /work/scripts/velocity_guard_turn4.py --ros-args --params-file /work/config/nav2_speed04_guard_055_squeeze_07_turn.yaml > /study/nav-logs/deep-guard.log 2>&1'],check=True)
command('start_sensors');command('resume_localization');command('resume_nav')

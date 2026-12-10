"""Repeat the critical paused case without concurrent unit tests, then time cold startup."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
p=argparse.ArgumentParser();p.add_argument('--state',required=True);p.add_argument('--audio',required=True);a=p.parse_args();root=Path(__file__).parent

def command(op):subprocess.run([sys.executable,str(root/'nav_command.py'),'--state',a.state,op],check=True)
subprocess.run([sys.executable,str(root/'pin_nav.py'),'--cpus','0,1,2,3,4,5,6,7'],check=True)
command('pause_nav');command('pause_localization');command('stop_sensors')
subprocess.run([sys.executable,str(root/'run_audio_matrix.py'),'--state',a.state,'--label','all-paused-asr-repeat','--audio',a.audio,'--seconds','45','--asr'],check=True)
# The earlier paused-ASR sample overlapped a unit-regression run; do not use it as primary evidence.
(Path(a.state)/'excluded.json').write_text(json.dumps({'all-paused-asr':'Overlapped unit-regression process; repeated cleanly as all-paused-asr-repeat','pilot-1':'Setup trials; input node exited before logger fix. Excluded from final matrix.'}))
subprocess.run([sys.executable,str(root/'cold_cycle.py'),'--state',a.state],check=True)
queries={
 'map_parameter':'ros2 param get /map_server yaml_filename',
 'localization_lifecycle':'for node in map_server amcl; do ros2 lifecycle get /"$node" || exit 1; done',
 'navigation_lifecycle':'for node in planner_server controller_server bt_navigator; do ros2 lifecycle get /"$node" || exit 1; done',
 'fresh_snapshot':'exec python3 /work/scripts/read_current_pose.py --snapshot',
}
results=[]
for name,query in queries.items():
 started=time.monotonic()
 result=subprocess.run(['docker','exec','-e','ROS_LOCALHOST_ONLY=0','-e','ROS_LOG_DIR=/study/nav-logs/ros','guidebot-resource-study','bash','-c','source /opt/ros/humble/setup.bash; '+query],capture_output=True,text=True,timeout=30)
 results.append(dict(name=name,seconds=time.monotonic()-started,returncode=result.returncode,stdout=result.stdout[-1200:],stderr=result.stderr[-1200:]))
(Path(a.state)/'serial-cli-costs.json').write_text(json.dumps(results));print(json.dumps(results))

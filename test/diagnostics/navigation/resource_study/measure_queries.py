"""Read-only CLI readiness query cost in the isolated experiment container."""
import argparse,json,subprocess,time
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--state',required=True);a=p.parse_args()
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

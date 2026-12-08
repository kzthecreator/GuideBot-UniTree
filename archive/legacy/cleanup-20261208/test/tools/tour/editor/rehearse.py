"""Run an editor package only while its draft and source still match."""
import argparse, json, sys, runpy, builtins, os
from pathlib import Path
os.environ['GUIDEBOT_MOTION_BUILD_DIR']=str(Path.home()/'.local/share/guidebot/deps/motion/build-live-a-core-v2')
ROOT=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(Path(__file__).parent))
sys.path.insert(0,str(ROOT/'test/experiments/gesture_from_audio'))
if __name__=='__main__':
 parser=argparse.ArgumentParser(add_help=False);parser.add_argument('--result',type=Path,required=True);args,_=parser.parse_known_args()
 import server
 summary=json.loads((args.result/'summary.json').read_text());draft=server.read()
 if summary.get('execution_policy')!='adaptive_v4':raise SystemExit('旧演示包不支持独立帧锚点，请在网页重新准备。')
 if summary['editor_revision']!=draft['revision'] or summary['editor_source_hash']!=server.digest(server.sources()):raise SystemExit('演示包已过期，请在网页重新准备。')
 if '--web-start' in sys.argv:
  sys.argv.remove('--web-start')
  builtins.input=lambda prompt='': ''
 runpy.run_path(str(ROOT/'test/experiments/gesture_from_audio/rehearse.py'),run_name='__main__')

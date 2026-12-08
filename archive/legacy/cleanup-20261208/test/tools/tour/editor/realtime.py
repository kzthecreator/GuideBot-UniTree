"""Existing audio -> live model planning, isolated from executable gesture caches."""
import argparse,builtins,hashlib,io,json,sys,time,wave
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
STATE=Path.home()/'.local/share/guidebot/tours/action-editor'

def tracks():
 from GuideBot.task.guide.assets import load_bundle
 b=load_bundle();directory=STATE/'realtime-tracks'/b['definition']['bundle_id'];directory.mkdir(parents=True,exist_ok=True)
 result=[]
 for index,pid in enumerate(('point_0','point_1'),1):
  plan=json.loads((ROOT/'GuideBot/task/guide/config/motion_plans'/(pid+'.json')).read_text());text=plan['text'];end=None
  if pid=='point_1':
   sections=json.loads((ROOT/'GuideBot/task/guide/config/review/edit_segments.json').read_text())['points'];parts=next(p['segments'] for p in sections if p['point_id']==pid);offset=parts[1]['text_end'];text=text[:offset]
   base=0
   for seg in plan['segments']:
    found=next((a for a in seg['prepared']['anchors'] if base+a['text_offset']>=offset),None)
    if found is not None:end=seg['start_s']+found['start']-seg['prefix_s'];break
    base+=len(seg['prepared']['text'])
   if end is None:raise ValueError('Missing short-track end anchor')
  source=Path(plan['source_audio']);data=source.read_bytes()
  if hashlib.sha256(data).hexdigest()!=plan['source_sha256']:raise ValueError('Recording source changed')
  with wave.open(io.BytesIO(data),'rb') as w:
   params=w.getparams();frames=w.getnframes() if end is None else round(end*w.getframerate());pcm=w.readframes(frames)
  audio=directory/('audio%d.wav'%index);textpath=audio.with_suffix('.md')
  if not audio.exists():
   tmp=audio.with_suffix('.tmp')
   with wave.open(str(tmp),'wb') as w:w.setparams(params);w.writeframes(pcm)
   tmp.replace(audio)
  if not textpath.exists():textpath.write_text(text)
  duration=frames/params.framerate
  result.append(dict(id='audio%d'%index,label='开场白' if pid=='point_0' else '沙盘前：定位与区位',duration_s=duration,text=text,audio='/live-audio/audio%d.wav'%index,directory=str(directory)))
 return result

def launch_args(track,cache_directory):
 return ['--audio-directory',track['directory'],'--only',track['id'],'--refresh','--cache-directory',str(cache_directory)]

def main():
 p=argparse.ArgumentParser();p.add_argument('--track',choices=('audio1','audio2'),required=True);p.add_argument('--web-start',action='store_true');p.add_argument('--dry-run',action='store_true');args=p.parse_args()
 selected=next(t for t in tracks() if t['id']==args.track)
 from test.tools.gesture.audio_buttons import main as run
 options=launch_args(selected,STATE/'live-runs'/str(time.time_ns())/'cache')
 if args.dry_run:options+=['--dry-run']
 if args.web_start:
  # Only an explicit web start authorizes the existing Enter-gated runner.
  builtins.input=lambda prompt='': ''
 raise SystemExit(run(options))
if __name__=='__main__':main()

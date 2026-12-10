"""Tailscale tour action editor. Explicit browser start launches an isolated robot rehearsal."""
import io, copy, hashlib, json, sys, threading, wave, shlex, subprocess, signal, time, os, re, math
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
ROOT=Path(__file__).resolve().parents[4]; sys.path.insert(0,str(ROOT)); sys.path.insert(0,str(ROOT/'test/experiments/gesture_from_audio'))
os.environ['GUIDEBOT_MOTION_BUILD_DIR']=str(Path.home()/'.local/share/guidebot/deps/motion/build-live-a-core-v2')
from GuideBot.actions.catalog import Catalog
from GuideBot.actions.timing import compile_intent
from GuideBot.actions.core_timing import adaptive_transition
from complete_plan import native_validate
STATE=Path.home()/'.local/share/guidebot/tours/action-editor'; STATE.mkdir(parents=True,exist_ok=True)
LOCK=threading.Lock()
PLAN_DIR=ROOT/'archive/legacy/cleanup-20261208/GuideBot/task/guide/config/motion_plans'
if os.environ.get('GUIDEBOT_EDITOR_PARALLEL_EMPHASIS')=='1':
 PLAN_DIR=ROOT/'archive/legacy/cleanup-20261208/GuideBot/task/guide/config/review/parallel-emphasis-v1'
 STATE=STATE/'parallel-emphasis-v1';STATE.mkdir(parents=True,exist_ok=True)
from GuideBot.task.guide.manual import source_audio_path

def sentence_sections(plans):
 result=[]
 for pid,plan in plans.items():
  boundaries=[]; offset=0
  for seg in plan['segments']:
   prepared=seg['prepared']
   boundaries.extend((offset+r['text_offset'],round(seg['start_s']*24000)+r['offset_samples'])
                     for r in prepared['resume_points'])
   offset+=len(prepared['text'])
  boundaries.append((offset,round(plan['segments'][-1]['end_s']*24000)))
  sentences=[]
  for number,((lo,start),(hi,end)) in enumerate(zip(boundaries,boundaries[1:]),1):
   text=plan['text'][lo:hi]
   sentences.append(dict(id=f'{pid}_sentence_{number}',number=number,title=text,
                         text_start=lo,text_end=hi,sample_start=start,sample_end=end))
  result.append(dict(point_id=pid,segments=sentences))
 return result

def sentence_range(pid, first_id, last_id):
 sentences=next(p['segments'] for p in sentence_sections(sources()) if p['point_id']==pid)
 ids=[s['id'] for s in sentences]
 first,last=ids.index(first_id),ids.index(last_id)
 if last<first:raise ValueError('结束句须在起始句之后')
 return sentences[first],sentences[last]

def clip_audio(pid, start, end, prefix=0, suffix=0):
 source=source_audio_path(sources()[pid])
 with wave.open(str(source),'rb') as w:
  if w.getframerate()!=24000 or end>w.getnframes():raise ValueError('原录音与逐句切点不匹配')
  params=w.getparams(); size=w.getsampwidth()*w.getnchannels()
  w.setpos(start); data=bytes(prefix*size)+w.readframes(end-start)+bytes(suffix*size)
 out=io.BytesIO()
 with wave.open(out,'wb') as w:w.setparams(params);w.writeframes(data)
 return out.getvalue()

def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def sources():return {p:json.loads((PLAN_DIR/(p+'.json')).read_text()) for p in ('point_1','point_2')}
def initial():
 plans=sources(); points={}
 for pid,p in plans.items():
  anchors=[]; actions=[]; off=0
  for seg in p['segments']:
   prep=seg['prepared']; aa=prep['anchors']; start=seg['start_s']
   for a in aa:anchors.append(dict(offset=off+a['text_offset'],start=start+a['start'],text=a['text']))
   for a in prep['plans']:
    keys=[dict(frame=k['frame'],offset=off+next(x['text_offset'] for x in aa if x['index']==k['unit'])) for k in a['keyframes']]
    actions.append(dict(id=pid+'_a'+str(len(actions)+1),action=a['action'],keyframes=keys,hold_s=a.get('hold_s',0),deleted=False))
    if a.get('transition_s',.5)<.5:actions[-1]['transition_override_s']=a['transition_s']
   off+=len(prep['text'])
  assert off==len(p['text'])
  points[pid]=dict(text=p['text'],anchors=anchors,actions=actions)
 return dict(revision=0,source_hash=digest(plans),points=points,confirmed=[])
def read():return json.loads((STATE/'draft.json').read_text()) if (STATE/'draft.json').exists() else initial()
def write(d):
 tmp=STATE/'draft.tmp';tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2));tmp.replace(STATE/'draft.json')
def validate(d):
 if d['source_hash']!=digest(sources()):raise ValueError('正式源已变化，请重新载入并人工合并草稿')
 cat=Catalog(); baseline=initial(); output={}; issues=[]; details=[]
 sections={p['point_id']:p['segments'] for p in sentence_sections(sources())}
 def issue(message,*actions,warning=False,transition_fix=None):
  touched=[s for s in sections[pid] if any(s['text_start']<=k['offset']<s['text_end']
           for a in actions for k in a['keyframes'])]
  label='、'.join('第%d句「%s」'%(s['number'],s['title'][:14]) for s in touched)
  text=pid+' '+(label+' · ' if label else '')+message
  if not warning:issues.append(text)
  details.append(dict(point=pid,sentences=[s['id'] for s in touched],message=text,warning=warning,action_ids=[a['id'] for a in actions],transition_fix=transition_fix))
 for pid,p in d['points'].items():
  b=baseline['points'][pid]
  if p['text']!=b['text'] or p['anchors']!=b['anchors']:raise ValueError('不允许更改原文或时间戳')
  ids=[a['id'] for a in p['actions']]; original={a['id'] for a in b['actions']}
  if len(ids)!=len(set(ids)) or not original.issubset(ids):raise ValueError('动作ID重复或原动作丢失；请使用删除标记')
  if any(x not in original and not re.fullmatch(pid+r'_new_[a-f0-9]{32}',x) for x in ids):raise ValueError('新增动作ID无效')
  aa={i:dict(start=a['start']) for i,a in enumerate(p['anchors'])}; rows=[]
  previous=cat.assets['B_Neutral_Rest']['points'][-1][1]
  for a in sorted(p['actions'],key=lambda x:x['keyframes'][0]['offset'] if x['keyframes'] else -1):
   if a['deleted']:continue
   try:
    if a['action'] not in cat.actions:raise ValueError('动作未启用')
    if not a['keyframes']:raise ValueError('至少需要一个到位锚点')
    if not isinstance(a['hold_s'],(int,float)) or not math.isfinite(a['hold_s']) or a['hold_s']<0:raise ValueError('保持时间无效')
    previous_frame=-1;previous_offset=-1
    for k in a['keyframes']:
     if type(k['frame']) is not int or not 0<=k['frame']<cat.assets[a['action']]['frames']:raise ValueError('姿态编号越界')
     if k['frame']<=previous_frame or k['offset']<=previous_offset:raise ValueError('多个锚点的姿态和关键词必须依次递增')
     previous_frame=k['frame'];previous_offset=k['offset']
    keys=[]
    for k in a['keyframes']:
     unit=next(i for i,x in enumerate(p['anchors']) if x['offset']==k['offset']);keys.append(dict(frame=k['frame'],unit=unit))
    asset=cat.assets[a['action']];recommended=adaptive_transition(previous,asset)
    minimum=.5
    if rows and rows[-1]['action']==a['action']=='B_Single_Emphasis':
     displacement=max(abs(end-start) for end,start in zip(previous,asset['points'][0][1]))
     minimum=min(.5,math.ceil(1000*displacement/asset['metadata']['safety']['max_velocity_rad_s'])/1000)
    override=a.get('transition_override_s')
    if override is not None and (type(override) not in (int,float) or not minimum<=override<=1):
     if type(override) not in (int,float) or not math.isfinite(override):
      raise ValueError('手动过渡必须是有效的秒数')
     corrected=max(minimum,min(1.,override))
     issue('%s 的过渡 %.3f 秒超出当前衔接范围 %.3f～1 秒'
           %(a['action'],override,minimum),a,
           transition_fix=dict(action_id=a['id'],seconds=corrected))
     # Use the nearest valid duration to diagnose subsequent connections.
     override=corrected
    entry=recommended if override is None else round(override,3)
    t=compile_intent(asset,keys,aa,a['hold_s'],allow_negative_start=not rows,transition_s=entry,minimum_transition_s=minimum);rows.append(dict(a,**t,minimum_transition_s=minimum,recommended_transition_s=recommended,transition_source='manual' if a.get('transition_override_s') is not None else 'pose_distance'));previous=asset['points'][-1][1]
    if t['start_s']<0:
     issue('%s 需要在录音开始前 %.3f 秒起手。试播会补足准备时间。若希望在开口后起手，请将到位词后移或缩短过渡时长。'
           %(a['action'],-t['start_s']),a,warning=True)
   except (ValueError,KeyError,StopIteration,IndexError) as e:
    message=str(e)
    if message=='intent_outside_playback_window':
     message='动作超出播放时间范围，请检查到位词、过渡和保持时长。'
    issue(a['action']+' · '+message,a)
  active=[]
  for current in sorted(rows,key=lambda row:row['start_s']):
   active=[prior for prior in active if current['start_s']+.001<prior['deadline_s']]
   for prior in active:
    overlap=prior['deadline_s']-current['start_s']
    suggested=math.floor((current['transition_s']-overlap-.005)*1000)/1000
    fix=None
    if (prior['keyframes'][0]['offset']<current['keyframes'][0]['offset']
        and suggested>=current['minimum_transition_s']):
     fix=dict(action_id=current['id'],seconds=suggested)
    issue('%s → %s，动作窗口冲突 %.3f 秒'%(prior['action'],current['action'],overlap),
          prior,current,transition_fix=fix)
   active.append(current)
  output[pid]=rows
 return dict(ok=not issues,issues=issues,details=details,timelines=output)
def prepare(d,pid,sid,last_id=None):
 check=validate(d)
 if last_id is not None:
  first,last=sentence_range(pid,sid,last_id)
  sentence_ids={f"{pid}_sentence_{n}" for n in range(first['number'],last['number']+1)}
  issues=[x['message'] for x in check['details'] if x['point']==pid and not x['warning']
          and (not x['sentences'] or sentence_ids.intersection(x['sentences']))]
  if issues:raise ValueError('\n'.join(issues))
  lo,hi=first['text_start'],last['text_end']
  actions=[a for a in check['timelines'][pid] if any(lo<=k['offset']<hi for k in a['keyframes'])]
  if any(not all(lo<=k['offset']<hi for k in a['keyframes']) for a in actions):
   raise ValueError('有动作的到位锚点跨出所选句子，请扩大播放范围以包含该动作的全部锚点')
  start,end=first['sample_start'],last['sample_end']
  return build_rehearsal(d,pid,f'{sid}_to_{last_id}',copy.deepcopy(actions),start,end)

 if not check['ok']:raise ValueError('\n'.join(check['issues']))
 sections=json.loads((ROOT/'archive/legacy/cleanup-20261208/GuideBot/task/guide/config/review/edit_segments.json').read_text())['points']; ss=next(p['segments'] for p in sections if p['point_id']==pid); idx=next(i for i,s in enumerate(ss) if s['id']==sid)
 lo=ss[max(0,idx-1)]['text_start'];hi=ss[min(len(ss)-1,idx+1)]['text_end'];allrows=check['timelines'][pid]
 chosen=[i for i,a in enumerate(allrows) if any(lo<=k['offset']<hi for k in a['keyframes'])]
 if not chosen:raise ValueError('此范围无动作可演示')
 # Include full neighbouring actions, never truncate motion at a review boundary.
 actions=copy.deepcopy(allrows[max(0,min(chosen)-1):min(len(allrows),max(chosen)+2)])
 return build_rehearsal(d,pid,sid,actions)

def build_rehearsal(d,pid,sid,actions,sample_start=None,sample_end=None):
 if actions:
  first=actions[0]
  cat=Catalog()
  override=first.get('transition_override_s')
  # A clipped rehearsal starts in neutral, so a repeat-only override does not apply.
  if override is not None and override<.5:override=None
  warmup=adaptive_transition(cat.assets['B_Neutral_Rest']['points'][-1][1],cat.assets[first['action']],override)
  first.update(transition_s=warmup,start_s=first['arrival_s']-warmup)
 p=d['points'][pid]; anchors=p['anchors']
 begin=sample_start/24000 if sample_start is not None else max(0,actions[0]['start_s']-1.5)
 lead=1.
 if actions:
  lead=max(lead,math.ceil((begin-actions[0]['start_s']+.3)*24000)/24000)
 shift=lead-begin
 out=STATE/'rehearsals'/('adaptive-v4-r%d-%s'%(d['revision'],sid));out.mkdir(parents=True,exist_ok=True)
 cat=Catalog(); start=actions[0]['start_s']+shift if actions else lead
 steps=[dict(type=cat.assets['B_Neutral_Rest']['entry']['type'],name='B_Neutral_Rest',transition_ms=1,hold_ms=round(start*1000)-1)]
 for i,a in enumerate(actions):
  for k in ('start_s','arrival_s','end_s','deadline_s'):a[k]+=shift
  a['dispatch_s']=a['start_s'];a['start_unit']=a['arrival_unit']=0
  nxt=actions[i+1]['start_s']+shift if i+1<len(actions) else a['end_s']
  hold=round(nxt*1000)-round(a['start_s']*1000)-round(a['transition_s']*1000)-round(a['core_s']*1000)
  if hold < -1:raise ValueError('所选动作重新计算起始过渡后发生冲突，请调整锚点')
  step=dict(type=cat.assets[a['action']]['entry']['type'],name=a['action'],transition_ms=round(a['transition_s']*1000),hold_ms=max(0,hold))
  if a['core_s']:step['duration_ms']=round(a['core_s']*1000)
  if a.get('frame_durations_s'):step['core_weights']=a['frame_durations_s']
  steps.append(step)
 sequence=dict(sequence_name='editor_'+sid,preserve_transition=True,steps=steps);native=native_validate(sequence,out)
 import re
 trajectory=float(re.search(r'([0-9.]+) s from first entry pose',native).group(1));end=trajectory-shift+1
 source=source_audio_path(sources()[pid])
 if sample_end is None:
  with wave.open(str(source),'rb') as w:sample_end=min(w.getnframes(),round(end*24000))
 suffix=max(0,math.ceil((trajectory+.5-lead)*24000)-(sample_end-round(begin*24000)))
 clip=clip_audio(pid,round(begin*24000),sample_end,round(lead*24000),suffix)
 (out/'audio.wav').write_bytes(clip)
 with wave.open(io.BytesIO(clip),'rb') as w:duration=w.getnframes()/w.getframerate()
 summary=dict(audio_only=not actions,execution_policy='adaptive_v4',editor_revision=d['revision'],editor_source_hash=d['source_hash'],mode='complete',replay_ready=True,action_limit=None,initial_pose='B_Neutral_Rest',audio_file='audio.wav',text=p['text'],timestamps=[dict(text=x['text'],start=x['start']+shift,text_offset=x['offset']) for x in anchors],actions=actions,sequence=sequence,trajectory_seconds=trajectory,validation=dict(audio_sha256=hashlib.sha256((out/'audio.wav').read_bytes()).hexdigest(),duration_seconds=duration),native_offline_checks=dict(status='passed',note=native),physical_execution_verified=False)
 (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));(out/'motion-snapshot.json').write_text(json.dumps({n:{k:cat.assets[n]['metadata'][k] for k in ('sha256','version')} for n in {'B_Neutral_Rest',*(a['action'] for a in actions)}}))
 from rehearse import load_plan
 load_plan(out,cat)
 command=shlex.join(['/home/kwx/.conda/envs/GuideBot/bin/python',str(ROOT/'test/tools/tour/editor/rehearse.py'),'--result',str(out),'--robot'])
 if PLAN_DIR.name=='parallel-emphasis-v1':command='GUIDEBOT_EDITOR_PARALLEL_EMPHASIS=1 '+command
 return dict(selection=sid,command=command,path=str(out),revision=d['revision'],status='离线检查通过，等待在终端按 Enter；尚未执行真机',audio='/rehearsals/'+out.name+'/audio.wav')
RUN = {'process': None, 'state': 'idle', 'log': None, 'segment': None, 'revision': None}
def live_timeline(log_text):
 match=re.search(r'实机回放日志：([^\r\n]+)',log_text)
 if not match:return []
 directory=Path(match.group(1).strip()).resolve()
 try:directory.relative_to(Path.home()/'.local/state/guidebot/ros2')
 except ValueError:return []
 path=directory/'recorded-playback.jsonl'
 if not path.exists():return []
 events=[];origin=None
 for line in path.read_text(errors='replace').splitlines():
  try:e=json.loads(line)
  except ValueError:continue
  if e.get('kind')=='playback.started':origin=e['monotonic'];break
 for line in path.read_text(errors='replace').splitlines():
  try:e=json.loads(line)
  except ValueError:continue
  if e.get('kind') not in {'gesture.command','gesture.skipped','gesture.planner_started','gesture.planner_result','gesture.execution_result'}:continue
  row={k:e[k] for k in ('kind','action','reason','success','job_id') if k in e}
  if origin is not None:
   row['at_s']=e['monotonic']-origin
   for src,dst in [('start_monotonic','start_s'),('arrival_monotonic','arrival_s'),('end_monotonic','end_s')]:
    if src in e:row[dst]=e[src]-origin
  events.append(row)
 return events[-300:]
def conversation_timeline(log_text):
 match=re.search(r'Session logs: ([^\r\n]+)',log_text)
 if not match:return []
 directory=Path(match.group(1).strip()).resolve()
 try:directory.relative_to(Path.home()/'.local/state/guidebot/ros2')
 except ValueError:return []
 path=directory/'gesture.jsonl'
 if not path.exists():return []
 events=[];origin=None
 for line in path.read_text(errors='replace').splitlines():
  try:e=json.loads(line)
  except ValueError:continue
  if e.get('kind') not in {'gesture.command','gesture.skipped','gesture.execution_result','gesture.error','gesture.planner_result'}:continue
  if origin is None:origin=e.get('start_monotonic',e.get('monotonic',0.))
  row={k:e[k] for k in ('kind','action','reason','success','job_id','response_id','outcome') if k in e}
  for src,dst in [('start_monotonic','start_s'),('arrival_monotonic','arrival_s'),('end_monotonic','end_s')]:
   if src in e:row[dst]=e[src]-origin
  events.append(row)
 return events[-300:]
def run_status():
 proc=RUN['process']
 if proc is not None and proc.poll() is not None and RUN['state'] in ('running','stopping'):
  RUN['state']='stopped' if RUN['state']=='stopping' else ('completed' if proc.returncode==0 else 'failed')
 log=RUN['log']
 log_text=Path(log).read_text(errors='replace') if log and Path(log).exists() else ''
 return dict(state=RUN['state'],segment=RUN['segment'],revision=RUN['revision'],returncode=proc.poll() if proc else None,log=log_text[-14000:],timeline=conversation_timeline(log_text) if RUN['segment']=='正式实时对话' else live_timeline(log_text) if str(RUN['segment']).startswith('实时规划') else [],conversation_active='ROS2 session active.' in log_text)
def start_robot(d,pid,sid,last_id=None):
 if run_status()['state'] in ('running','stopping'):raise ValueError('已有真机演示在执行，请先停止或等待结束')
 package=prepare(d,pid,sid,last_id)
 out=Path(package['path']);log=STATE/('robot-%s-%s.log'%(time.time_ns(),sid))
 # Browser start is explicit authorization. Only the dedicated child bypasses the terminal prompt.
 command=['/home/kwx/.conda/envs/GuideBot/bin/python','-u',str(ROOT/'test/tools/tour/editor/rehearse.py'),'--result',str(out),'--robot','--web-start']
 with log.open('w') as f:
  proc=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,cwd=str(ROOT),start_new_session=True)
 RUN.update(process=proc,state='running',log=str(log),segment=package.get('selection',sid),revision=d['revision'])
 return dict(package=package,execution=run_status())
def start_realtime(d,track_id):
 if run_status()['state'] in ('running','stopping'):raise ValueError('已有演示在执行，请先停止或等待结束')
 from realtime import tracks
 if track_id not in {t['id'] for t in tracks()}:raise ValueError('未知录音')
 log=STATE/('realtime-%s.log'%time.time_ns())
 command=['/home/kwx/.conda/envs/GuideBot-timestamps-gpu/bin/python','-u',str(ROOT/'test/tools/tour/editor/realtime.py'),'--track',track_id,'--web-start']
 with log.open('w') as f:
  proc=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,cwd=str(ROOT),start_new_session=True)
 RUN.update(process=proc,state='running',log=str(log),segment='实时规划 '+track_id,revision=d['revision'])
 return run_status()
def start_conversation(d):
 if run_status()['state'] in ('running','stopping'):raise ValueError('已有测试在执行，请先停止或等待结束')
 log=STATE/('conversation-%s.log'%time.time_ns())
 command=['/home/kwx/.conda/envs/GuideBot-timestamps-gpu/bin/python','-u',str(ROOT/'main.py'),'--service','conversation','--gesture-backend','unitree']
 # The browser button replaces only Enter authorization; official launcher settings are retained.
 env=dict(os.environ);env.pop('GUIDEBOT_GESTURE_EXPERIMENT',None)
 with log.open('w') as f:
  proc=subprocess.Popen(command,stdin=subprocess.PIPE,text=True,stdout=f,stderr=subprocess.STDOUT,cwd=str(ROOT),start_new_session=True,env=env)
 RUN.update(process=proc,state='running',log=str(log),segment='正式实时对话',revision=d['revision'])
 try:proc.stdin.write('\n');proc.stdin.flush()
 except BrokenPipeError:pass
 return run_status()
def stop_robot():
 proc=RUN['process']
 if proc and proc.poll() is None and RUN['state']!='stopping':
  RUN['state']='stopping'
  try:
   proc.send_signal(signal.SIGINT)
  except ProcessLookupError:
   pass
 return run_status()
class Handler(BaseHTTPRequestHandler):
 def send(self,data,status=200,kind='application/json'):
  raw=json.dumps(data,ensure_ascii=False).encode() if kind=='application/json' else data;self.send_response(status);self.send_header('Content-Type',kind+'; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
 def do_GET(self):
  try:
   path=self.path.split('?')[0]
   if path=='/api/realtime-tracks':
    from realtime import tracks
    return self.send([dict(t,directory=None) for t in tracks()])
   if path.startswith('/live-audio/'):
    from realtime import tracks
    t=next(x for x in tracks() if x['id']+'.wav'==Path(path).name)
    return self.send((Path(t['directory'])/(t['id']+'.wav')).read_bytes(),kind='audio/wav')
   if path=='/conversation':return self.send((Path(__file__).parent/'conversation.html').read_bytes(),kind='text/html')
   if path=='/realtime':return self.send((Path(__file__).parent/'realtime.html').read_bytes(),kind='text/html')
   if path=='/api/execution':
    with LOCK:return self.send(run_status())
   if path=='/api/state':
    d=read();cat=Catalog();return self.send(dict(draft=d,sections=sentence_sections(sources()),catalog=[dict(id=n,name=cat.definitions[n].get('name',n),description=cat.definitions[n].get('description',''),frames=cat.assets[n]['frames']) for n in cat.actions],validation=validate(d)))
   if path.startswith('/sentences/'):
    _,_,pid,first_id,last_id=path.split('/')
    first,last=sentence_range(pid,first_id,last_id)
    return self.send(clip_audio(pid,first['sample_start'],last['sample_end']),kind='audio/wav')
   if path.startswith('/clips/'):
    f=Path('/home/kwx/guidebot-reports/action-segments-20261205')/Path(path).name
    return self.send(f.read_bytes(),kind='audio/wav')
   if path.startswith('/rehearsals/') and path.endswith('/audio.wav'):
    f=(STATE/path.lstrip('/')).resolve();f.relative_to(STATE);return self.send(f.read_bytes(),kind='audio/wav')
   if path=='/':return self.send((Path(__file__).parent/'index.html').read_bytes(),kind='text/html')
   self.send({'error':'not found'},404)
  except Exception as e:self.send({'error':str(e)},400)
 def do_POST(self):
  try:
   origin=self.headers.get('Origin')
   if origin and origin!='http://'+self.headers.get('Host',''):raise ValueError('跨来源写入被拒绝')
   if self.headers.get('Content-Type')!='application/json':raise ValueError('需要JSON')
   size=int(self.headers['Content-Length'])
   if size>2000000:raise ValueError('请求过大')
   body=json.loads(self.rfile.read(size))
   with LOCK:
    d=read()
    if self.path=='/api/stop':return self.send(stop_robot())
    if body['revision']!=d['revision']:return self.send({'error':'草稿已在其他页面更新，请刷新'},409)
    if self.path=='/api/start-conversation':return self.send(start_conversation(d))
    if self.path=='/api/start-realtime':return self.send(start_realtime(d,body['track']))
    if self.path=='/api/start':return self.send(start_robot(d,body['point'],body['segment'],body.get('end_segment')))
    if run_status()['state'] in ('running','stopping'):raise ValueError('演示执行中，结束或停止后才能更改草稿或重新准备')
    if self.path=='/api/validate':
     return self.send(validate(body['draft']))
    if self.path=='/api/save':
     updated=body['draft'];updated['revision']=d['revision']+1;updated['confirmed']=[];check=validate(updated)
     if (STATE/'draft.json').exists():(STATE/('history-%d.json'%d['revision'])).write_text(json.dumps(d,ensure_ascii=False))
     write(updated);return self.send(dict(revision=updated['revision'],validation=check))
    if self.path=='/api/prepare':return self.send(prepare(d,body['point'],body['segment'],body.get('end_segment')))
    if self.path=='/api/confirm':
     check=validate(d)
     if not check['ok']:raise ValueError('冲突未解决，不能确认')
     d['confirmed'].append(dict(segment=body['segment'],revision=d['revision'],user_reviewed=True));d['revision']+=1;write(d);return self.send({'revision':d['revision']})
    raise ValueError('未知操作')
  except Exception as e:self.send({'error':str(e)},400)
if __name__=='__main__':
 import argparse
 parser=argparse.ArgumentParser();parser.add_argument('--host',default='100.101.36.77');parser.add_argument('--port',type=int,default=8780)
 parser.add_argument('--parallel-emphasis',action='store_true')
 args=parser.parse_args()
 if args.parallel_emphasis:
  PLAN_DIR=ROOT/'archive/legacy/cleanup-20261208/GuideBot/task/guide/config/review/parallel-emphasis-v1'
  STATE=STATE/'parallel-emphasis-v1';STATE.mkdir(parents=True,exist_ok=True)
  os.environ['GUIDEBOT_EDITOR_PARALLEL_EMPHASIS']='1'
 ThreadingHTTPServer((args.host,args.port),Handler).serve_forever()

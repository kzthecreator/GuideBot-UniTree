"""Edit and rehearse gestures against the formal Task 2 scene assets."""
import argparse
import copy
import hashlib
import io
import json
import math
import re
import shlex
import sys
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REHEARSAL = ROOT / 'test/experiments/gesture_from_audio'
sys.path[:0] = [str(ROOT), str(REHEARSAL)]

from GuideBot.actions.catalog import Catalog, strict_json
from GuideBot.actions.core_timing import adaptive_transition, repeat_transition_minimum
from GuideBot.actions.timing import compile_intent
from GuideBot.asset_store import AssetStore, SCENES
from GuideBot.task.guide.registration import atomic_json
from GuideBot.robot.motion.paths import BUILD
from complete_plan import native_validate

STATE = Path.home() / '.local/state/guidebot/tour-scene-editor'
LOCK = threading.Lock()


def sources():
    store = AssetStore()
    return {point: store.get(scene) for point, scene in SCENES.items()}


def sentence_sections(plans):
    sections = []
    for point, scene in plans.items():
        text = scene['text']
        duration = scene['timestamps']['duration_s']
        anchors = scene['actions']['anchors']
        boundaries = [(0, 0)]
        for match in re.finditer(r'[。！？!?；;]+[”’」』）】]*\s*', text):
            anchor = next((a for a in anchors if a['text_offset'] >= match.end()), None)
            if anchor:
                boundary = (anchor['text_offset'], round(anchor['start'] * 24000))
                if boundary[1] > boundaries[-1][1]:
                    boundaries.append(boundary)
        boundaries.append((len(text), round(duration * 24000)))
        sentences = [
            dict(id=f'{point}_sentence_{number}', number=number, title=text[lo:hi],
                 text_start=lo, text_end=hi, sample_start=start, sample_end=end)
            for number, ((lo, start), (hi, end)) in enumerate(zip(boundaries, boundaries[1:]), 1)
        ]
        sections.append(dict(point_id=point, segments=sentences))
    return sections


def source_hash(plans):
    return digest({point: scene['manifest'] for point, scene in plans.items()})


def initial(plans):
    points = {}
    for point, scene in plans.items():
        prepared = scene['actions']
        anchors = [dict(offset=a['text_offset'], start=a['start'], text=a['text'])
                   for a in prepared['anchors']]
        actions = [
            dict(id=f'{point}_a{number}', action=row['action'], hold_s=row.get('hold_s', 0),
                 transition_override_s=row.get('transition_s', .5), deleted=False,
                 keyframes=[dict(frame=k['frame'], offset=anchors[k['unit']]['offset'])
                            for k in row['keyframes']])
            for number, row in enumerate(prepared['plans'], 1)
        ]
        points[point] = dict(text=scene['text'], anchors=anchors, actions=actions)
    return dict(revision=0, source_hash=source_hash(plans), points=points, confirmed=[])


def read(plans):
    path = STATE / 'draft.json'
    if path.exists():
        return strict_json(path.read_text())
    return initial(plans)

def sentence_range(plans, pid, first_id, last_id):
 sentences=next(p['segments'] for p in sentence_sections(plans) if p['point_id']==pid)
 ids=[s['id'] for s in sentences]
 first,last=ids.index(first_id),ids.index(last_id)
 if last<first:raise ValueError('结束句须在起始句之后')
 return sentences[first],sentences[last]

def clip_audio(source, start, end, prefix=0, suffix=0):
 with wave.open(str(source),'rb') as w:
  if w.getframerate()!=24000 or end>w.getnframes():raise ValueError('原录音与逐句切点不匹配')
  params=w.getparams(); size=w.getsampwidth()*w.getnchannels()
  w.setpos(start); data=bytes(prefix*size)+w.readframes(end-start)+bytes(suffix*size)
 out=io.BytesIO()
 with wave.open(out,'wb') as w:w.setparams(params);w.writeframes(data)
 return out.getvalue()

def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def validate(d, plans):
 if d['source_hash']!=source_hash(plans):raise ValueError('正式源已变化，请重新载入并人工合并草稿')
 cat=Catalog(); baseline=initial(plans); output={}; issues=[]; details=[]
 sections={p['point_id']:p['segments'] for p in sentence_sections(plans)}
 def issue(message,*actions,warning=False,transition_fix=None):
  touched=[s for s in sections[pid] if any(s['text_start']<=k['offset']<s['text_end']
           for a in actions for k in a['keyframes'])]
  label='、'.join('第%d句「%s」'%(s['number'],s['title'][:14]) for s in touched)
  text=pid+' '+(label+' · ' if label else '')+message
  if not warning:issues.append(text)
  details.append(dict(point=pid,sentences=[s['id'] for s in touched],message=text,warning=warning,action_ids=[a['id'] for a in actions],transition_fix=transition_fix))
 if set(d['points']) != set(plans):raise ValueError('草稿站点与正式素材不一致')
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
    if not isinstance(a['hold_s'],(int,float)) or not math.isfinite(a['hold_s']) or not 0<=a['hold_s']<=30:raise ValueError('保持时间无效')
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
     minimum=min(.5,repeat_transition_minimum(asset))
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
    t=compile_intent(asset,keys,aa,a['hold_s'],allow_negative_start=True,transition_s=entry,minimum_transition_s=minimum);rows.append(dict(a,**t,minimum_transition_s=minimum,recommended_transition_s=recommended,transition_source='manual' if a.get('transition_override_s') is not None else 'pose_distance'));previous=asset['points'][-1][1]
    if t['start_s']<0:
     issue('%s 需要在录音开始前 %.3f 秒起手。试播会补足准备时间。若希望在开口后起手，请将到位词后移或缩短过渡时长。'
           %(a['action'],-t['start_s']),a)
    if t['deadline_s']>plans[pid]['timestamps']['duration_s']:
     issue(a['action']+' 的动作结束时间超出整段音频',a)
   except (ValueError,KeyError,StopIteration,IndexError) as e:
    message=str(e)
    if message=='intent_outside_playback_window':
     message='动作超出播放时间范围，请检查到位词、过渡和保持时长。'
    issue(a['action']+' · '+message,a)
  active=[]
  for current in sorted(rows,key=lambda row:row['start_s']):
   active=[prior for prior in active if current['start_s']<prior['deadline_s']]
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
def prepare(d,plans,pid,sid,last_id,*,state_dir=None):
 check=validate(d,plans)
 first,last=sentence_range(plans,pid,sid,last_id)
 sentence_ids={f"{pid}_sentence_{n}" for n in range(first['number'],last['number']+1)}
 issues=[x['message'] for x in check['details'] if x['point']==pid and not x['warning']
         and (not x['sentences'] or sentence_ids.intersection(x['sentences']))]
 if issues:raise ValueError('\n'.join(issues))
 lo,hi=first['text_start'],last['text_end']
 actions=[a for a in check['timelines'][pid] if any(lo<=k['offset']<hi for k in a['keyframes'])]
 if any(not all(lo<=k['offset']<hi for k in a['keyframes']) for a in actions):
  raise ValueError('有动作的到位锚点跨出所选句子，请扩大播放范围以包含该动作的全部锚点')
 start,end=first['sample_start'],last['sample_end']
 return build_rehearsal(d,pid,plans[pid]['audio'],f'{sid}_to_{last_id}',copy.deepcopy(sorted(actions,key=lambda row:row['start_s'])),start,end,state_dir=state_dir)

def build_rehearsal(d,pid,source,sid,actions,sample_start,sample_end,*,state_dir=None):
 if actions:
  first=actions[0]
  cat=Catalog()
  override=first.get('transition_override_s')
  # A clipped rehearsal starts in neutral, so a repeat-only override does not apply.
  if override is not None and override<.5:override=None
  warmup=adaptive_transition(cat.assets['B_Neutral_Rest']['points'][-1][1],cat.assets[first['action']],override)
  first.update(transition_s=warmup,start_s=first['arrival_s']-warmup)
 p=d['points'][pid]; anchors=p['anchors']
 begin=sample_start/24000
 lead=1.
 if actions:
  lead=max(lead,math.ceil((begin-actions[0]['start_s']+.3)*24000)/24000)
 shift=lead-begin
 out=(STATE if state_dir is None else state_dir)/'rehearsals'/('adaptive-v4-r%d-%s'%(d['revision'],sid));out.mkdir(parents=True,exist_ok=True)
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
 trajectory=float(re.search(r'([0-9.]+) s from first entry pose',native).group(1))
 suffix=max(0,math.ceil((trajectory+.5-lead)*24000)-(sample_end-round(begin*24000)))
 clip=clip_audio(source,sample_start,sample_end,round(lead*24000),suffix)
 (out/'audio.wav').write_bytes(clip)
 with wave.open(io.BytesIO(clip),'rb') as w:duration=w.getnframes()/w.getframerate()
 summary=dict(audio_only=not actions,execution_policy='adaptive_v4',editor_revision=d['revision'],editor_source_hash=d['source_hash'],mode='complete',replay_ready=True,action_limit=None,initial_pose='B_Neutral_Rest',audio_file='audio.wav',text=p['text'],timestamps=[dict(text=x['text'],start=x['start']+shift,text_offset=x['offset']) for x in anchors],actions=actions,sequence=sequence,trajectory_seconds=trajectory,validation=dict(audio_sha256=hashlib.sha256((out/'audio.wav').read_bytes()).hexdigest(),duration_seconds=duration),native_offline_checks=dict(status='passed',note=native),physical_execution_verified=False)
 (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));(out/'motion-snapshot.json').write_text(json.dumps({n:{k:cat.assets[n]['metadata'][k] for k in ('sha256','version')} for n in {'B_Neutral_Rest',*(a['action'] for a in actions)}}))
 from rehearse import load_plan
 if actions:load_plan(out,cat)
 command=' '.join(shlex.quote(str(arg)) for arg in
                  ('env', 'GUIDEBOT_MOTION_BUILD_DIR='+str(BUILD), sys.executable, REHEARSAL/'rehearse.py','--result',out,'--robot')) if actions else ''
 return dict(selection=sid,command=command,path=str(out),revision=d['revision'],status='离线检查通过，等待在终端按 Enter；尚未执行真机',audio='/rehearsals/'+out.name+'/audio.wav')

class Handler(BaseHTTPRequestHandler):
    def send(self, value, status=200, kind='application/json'):
        data = json.dumps(value, ensure_ascii=False).encode() if kind == 'application/json' else value
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        try:
            path = self.path.split('?', 1)[0]
            if path == '/':
                return self.send(Path(__file__).with_name('index.html').read_bytes(), kind='text/html; charset=utf-8')
            if path == '/api/state':
                with LOCK:
                    plans = sources()
                    draft = read(plans)
                    catalog = Catalog()
                    return self.send(dict(
                        draft=draft, sections=sentence_sections(plans), validation=validate(draft, plans),
                        catalog=[dict(id=name, name=catalog.definitions[name].get('name', name),
                                      description=catalog.definitions[name].get('description', ''),
                                      frames=catalog.assets[name]['frames']) for name in catalog.actions]))
            if path.startswith('/sentences/'):
                _, _, point, first, last = path.split('/')
                plans = sources()
                start, end = sentence_range(plans, point, first, last)
                return self.send(clip_audio(plans[point]['audio'], start['sample_start'], end['sample_end']), kind='audio/wav')
            if re.fullmatch(r'/rehearsals/adaptive-v4-r[0-9]+-point_[12]_sentence_[0-9]+_to_point_[12]_sentence_[0-9]+/audio.wav', path):
                return self.send((STATE / path.lstrip('/')).read_bytes(), kind='audio/wav')
            self.send({'error': '页面不存在'}, 404)
        except BrokenPipeError:
            return
        except (ValueError, KeyError, OSError, RuntimeError) as error:
            self.send({'error': str(error)}, 400)

    def do_POST(self):
        try:
            origin = self.headers.get('Origin')
            if origin and origin != 'http://' + self.headers.get('Host', ''):
                raise ValueError('跨来源写入被拒绝')
            if self.headers.get_content_type() != 'application/json':
                raise ValueError('需要 JSON')
            size = int(self.headers['Content-Length'])
            if not 0 < size <= 2_000_000:
                raise ValueError('请求大小无效')
            body = strict_json(self.rfile.read(size).decode())
            with LOCK:
                plans = sources()
                draft = read(plans)
                if body['revision'] != draft['revision']:
                    return self.send({'error': '草稿已在其他页面更新，请刷新'}, 409)
                if self.path == '/api/validate':
                    return self.send(validate(body['draft'], plans))
                if self.path == '/api/save':
                    updated = body['draft']
                    updated.update(revision=draft['revision'] + 1, confirmed=[])
                    check = validate(updated, plans)
                    if (STATE / 'draft.json').exists():
                        atomic_json(STATE / f"history-{draft['revision']}.json", draft)
                    atomic_json(STATE / 'draft.json', updated)
                    return self.send(dict(revision=updated['revision'], validation=check))
                if self.path == '/api/prepare':
                    return self.send(prepare(draft, plans, body['point'], body['segment'], body['end_segment']))
                if self.path == '/api/confirm':
                    if not validate(draft, plans)['ok']:
                        raise ValueError('草稿仍有时序冲突')
                    if body['segment'] not in {s['id'] for p in sentence_sections(plans) for s in p['segments']}:
                        raise ValueError('句子不存在')
                    draft['confirmed'].append(dict(segment=body['segment'], revision=draft['revision']))
                    draft['revision'] += 1
                    atomic_json(STATE / 'draft.json', draft)
                    return self.send({'revision': draft['revision']})
            self.send({'error': '操作不存在'}, 404)
        except BrokenPipeError:
            return
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
            self.send({'error': str(error)}, 400)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', default=8785, type=int)
    parser.add_argument('--state-dir', type=Path, default=STATE)
    args = parser.parse_args()
    STATE = args.state_dir.resolve()
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()

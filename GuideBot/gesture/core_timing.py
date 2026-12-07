"""Shared motion timing contract for live, offline and rehearsal planning."""
import math, json
from pathlib import Path
TRANSITION_S = .5  # Offline lower bound; live planning uses REALTIME_TRANSITION_S.
TRANSITION_MS = round(TRANSITION_S * 1000)

REALTIME_TRANSITION_S = .7

def transition_policy():
 p=Path(__file__).resolve().parents[2]/'developer/config/robot/motion_timing.json'
 d=json.loads(p.read_text())
 if (d.get('version')!=4 or d['realtime_transition_s']!=.7 or d['offline_transition_min_s']!=.5 or d['offline_transition_max_s']!=1. or not .1<=d['offline_reference_speed_rad_s']<=5):raise ValueError('Invalid transition policy')
 return d

def adaptive_transition(previous_pose, asset, override_s=None):
 d=transition_policy()
 if override_s is not None:
  if type(override_s) not in (int,float) or not math.isfinite(override_s) or not .5<=override_s<=1:raise ValueError('过渡时间必须在0.5～1秒之间')
  return round(override_s,3)
 target=asset['points'][0][1]
 if len(previous_pose)!=len(target) or not all(math.isfinite(x) for x in [*previous_pose,*target]):raise ValueError('Invalid transition boundary pose')
 delta=max(abs(a-b) for a,b in zip(previous_pose,target))
 return round(min(1.,max(.5,delta/d['offline_reference_speed_rad_s'])),3)

def repeat_transition_minimum(asset):
 start, end = asset['points'][0][1], asset['points'][-1][1]
 speed = asset['metadata']['safety']['max_velocity_rad_s']
 return math.ceil(1000 * max(abs(a-b) for a,b in zip(start,end)) / speed) / 1000

def enabled(asset):
 return True  # Compatibility helper: the shared policy now applies to every asset.
def minimum_core_ms(meta,frames):
 if frames<=1:return 0
 if 'minimum_core_ms' in meta:return meta['minimum_core_ms']
 p=meta.get('timing_profile')
 if p:return math.ceil(p['minimum_total_ms']*p['phase_weights']['core']/sum(p['phase_weights'].values()))
 return meta['nominal_duration_ms']
def preview_profile(core_ms,frames):
 if type(core_ms) is not int or not 0<=core_ms<=120000 or (frames>1 and core_ms==0):raise ValueError('最短核心时长无效')
 core_ms=core_ms if frames>1 else 0
 # Legacy native protocol adapter: fixed 0.5s entry + core, no hold; round-trip preview adds a separate return.
 return dict(phase_weights=dict(transition=TRANSITION_S,core=core_ms/1000,hold=0),minimum_total_ms=TRANSITION_MS+core_ms,frame_weights=[1.]*(frames-1) if frames>=3 else [])
def compile_core(asset,keyframes,anchors,hold_s,allow_negative_start,transition_s=TRANSITION_S, minimum_transition_s=TRANSITION_S):
 if type(transition_s) not in (int,float) or not math.isfinite(transition_s) or not minimum_transition_s<=transition_s<=1.:raise ValueError("Invalid transition duration")
 n=asset['frames'];floor=minimum_core_ms(asset['metadata'],n)/1000
 if not keyframes:raise ValueError('missing_keyframes')
 frames=[k['frame'] for k in keyframes]; targets=[anchors[k['unit']]['start'] for k in keyframes]
 if any(type(f) is not int or not 0<=f<n for f in frames) or any(b<=a for a,b in zip(frames,frames[1:])) or any(not math.isfinite(t) for t in targets) or any(b<=a for a,b in zip(targets,targets[1:])):raise ValueError('keyframes_not_increasing')
 base=floor/(n-1) if n>1 else 0
 # Unanchored tails retain equal default spacing. Anchored spans are independent.
 durations=[base]*(n-1)
 for f0,f1,t0,t1 in zip(frames,frames[1:],targets,targets[1:]):
  durations[f0:f1]=[(t1-t0)/(f1-f0)]*(f1-f0)
 core=sum(durations)
 if core+.001<floor:
  free=list(range(frames[0]))+list(range(frames[-1],n-1))
  if not free:raise ValueError('keywords_too_close_for_approved_core')
  extra=(floor-core)/len(free)
  for i in free:durations[i]+=extra
  core=sum(durations)
 arrival=targets[0]-sum(durations[:frames[0]]);start=arrival-transition_s
 if start<0 and not allow_negative_start:raise ValueError('intent_outside_playback_window')
 if not math.isfinite(hold_s) or hold_s<0:raise ValueError('invalid_hold')
 end=arrival+core+hold_s
 if end+.1>300 or core>120:raise ValueError('intent_outside_playback_window')
 return dict(start_s=start,arrival_s=arrival,end_s=end,transition_s=transition_s,core_s=core,hold_s=hold_s,deadline_s=end+.1,frame_durations_s=durations,timing_policy='core_v2')

"""Offline quote-keyframe plans for immutable tour audio; no hardware I/O."""
import audioop
import hashlib
import json
import math
from pathlib import Path

from GuideBot.configuration import read_prompt
from GuideBot.actions.catalog import Catalog, units_for
from GuideBot.actions.semantic import Chunk, bind_keyframes, instructions
from GuideBot.actions.timing import compile_intent
from GuideBot.task.guide.assets import digest, read_pcm


def signature(bundle, catalog):
    version=4  # Realtime 700ms; offline pose-dependent 500..1000ms.
    from GuideBot.actions.core_timing import transition_policy
    return digest(dict(version=version,transition_policy=transition_policy(), bundle_id=bundle['definition']['bundle_id'],
        audio=bundle['audio'], instructions=instructions(catalog, 'actions/preplan_prompt.md'),
        assets={name:dict(metadata=asset['metadata'], points=asset['points'])
                for name,asset in sorted(catalog.assets.items())}))


def validate_segment(segment, catalog, duration=None, *, timings=None):
    """Validate the whole cached segment before installing any scheduler state."""
    text=segment['text']
    if not isinstance(text,str) or not 0 < len(text) <= 12000:
        raise ValueError('Invalid prepared text')
    if 'resume_points' in segment:
        from GuideBot.task.guide.resume_points import validate_resume_points
        validate_resume_points(text, segment['resume_points'], duration)
    units=units_for(text)
    anchors=segment['anchors']
    if not isinstance(anchors,list) or len(anchors) != len(units):
        raise ValueError('Incomplete prepared anchors')
    previous=-1.
    for i,(anchor,unit) in enumerate(zip(anchors,units)):
        start=anchor['start']
        if (type(anchor['index']) is not int or anchor['index'] != i
                or anchor['text'] != unit['text'] or anchor['text_offset'] != unit['text_offset']
                or type(start) not in (int,float) or not math.isfinite(start)
                or start < 0 or start < previous or (duration is not None and start > duration)):
            raise ValueError('Invalid prepared anchor')
        previous=start
    rows=segment['plans']
    if not isinstance(rows,list) or len(rows)>100:
        raise ValueError('Invalid prepared plans')
    from GuideBot.actions.core_timing import repeat_transition_minimum
    plans=[];end=0.
    for row in rows:
        if 'keyframes' not in row:raise ValueError('Prepared plans require keyframes')
        minimum=.5
        if plans and plans[-1].action==row.get('action')=='B_Single_Emphasis':
            minimum=min(minimum,repeat_transition_minimum(catalog.assets[row['action']]))
        plan=catalog.validate(row,range(len(units)),[],minimum_transition_s=minimum)
        timing=compile_intent(catalog.assets[plan.action],plan.parameters['keyframes'],
                              {a['index']:a for a in anchors},plan.parameters['hold_s'],transition_s=plan.parameters.get('transition_s',.5),minimum_transition_s=minimum)
        if timing['start_s'] < end or (duration is not None and timing['deadline_s'] > duration):
            raise ValueError('Prepared plan overlaps or exceeds audio')
        end=timing['deadline_s'];plans.append(plan)
        if timings is not None:
            timings.append(timing)
    return units,plans


def compile_segment(text, rows, timestamps, catalog):
    anchors = [dict(index=i, text=u['text'], text_offset=u['text_offset'], start=t['start'])
               for i,(u,t) in enumerate(zip(units_for(text), timestamps))]
    if len(anchors) != len(units_for(text)) or len(timestamps) != len(anchors):
        raise ValueError('Incomplete offline alignment')
    from GuideBot.actions.core_timing import adaptive_transition
    bound=[];excluded=[]
    for row in rows:
        try:
            plan,source=bind_keyframes(catalog,row,Chunk(text,0,text));bound.append(plan)
        except ValueError as error:excluded.append(dict(action=row.get('action'),reason=str(error)))
    accepted=[];end=0.;previous=catalog.assets['B_Neutral_Rest']['points'][-1][1]
    for plan in sorted(bound,key=lambda p:p.parameters['keyframes'][0]['unit']):
        try:
            asset=catalog.assets[plan.action];entry=adaptive_transition(previous,asset)
            timing=compile_intent(asset,plan.parameters['keyframes'],{a['index']:a for a in anchors},plan.parameters['hold_s'],transition_s=entry)
            if timing['start_s']<end:raise ValueError('semantic_window_conflict')
            accepted.append(dict(action=plan.action,**plan.parameters,transition_s=entry));end=timing['deadline_s'];previous=asset['points'][-1][1]
        except ValueError as error:excluded.append(dict(action=plan.action,reason=str(error)))

    return dict(text=text, anchors=anchors, plans=accepted, excluded=excluded)


def prepare_gestures(bundle, planner, *, catalog=None, backend=None):
    """Called explicitly during registration, never on the live audio thread."""
    from GuideBot.conversation.alignment.timestamps import MonotonicBackend, text_units
    from GuideBot.task.guide.registration import atomic_json
    catalog=catalog or Catalog()
    segments={s['key']:s for p in bundle['definition']['points'] for s in p['segments']}
    result=dict(version=1, signature=signature(bundle,catalog), segments={})
    for key,segment in segments.items():
        if 'manual' in segment:
            prepared = segment['manual']['prepared']
            validate_segment(prepared, catalog, bundle['audio'][key]['duration_s'])
            result['segments'][key] = prepared
            continue
        if backend is None:
            backend = MonotonicBackend(threads=1,reuse_predictor=True,device='cuda')
        text=segment['text']
        pcm,_=audioop.ratecv(read_pcm(bundle,key),2,1,24000,16000,None)
        timestamps,_=backend.align(pcm,text_units(text),True)
        rows=planner.analyze(text)['actions']
        result['segments'][key]=compile_segment(text,rows,timestamps,catalog)
        duration=bundle['audio'][key]['duration_s']
        safe=[]
        for plan in result['segments'][key]['plans']:
            anchors={a['index']:a for a in result['segments'][key]['anchors']}
            timing=compile_intent(catalog.assets[plan['action']],plan['keyframes'],anchors,plan['hold_s'],transition_s=plan.get('transition_s',.5))
            if timing['deadline_s'] <= duration:
                safe.append(plan)
            else:result['segments'][key]['excluded'].append(dict(action=plan['action'],reason='beyond_audio_end'))
        result['segments'][key]['plans']=safe
    atomic_json(bundle['path']/'gestures.json',result)
    return dict(segments=len(segments),actions=sum(len(s['plans']) for s in result['segments'].values()),
                excluded=sum(len(s['excluded']) for s in result['segments'].values()))


def load_gestures(bundle, catalog=None):
    path=bundle['path']/'gestures.json'
    if not path.exists():return None
    catalog=catalog or Catalog()
    value=json.loads(path.read_text())
    if value.get('version') != 1 or value.get('signature') != signature(bundle,catalog):
        raise ValueError('Tour gesture plan is stale; rerun prepare --gestures')
    expected={s['key']:s['text'] for p in bundle['definition']['points'] for s in p['segments']}
    if set(value['segments']) != set(expected):raise ValueError('Incomplete tour gesture plan')
    for key,segment in value['segments'].items():
        if segment['text'] != expected[key]:raise ValueError('Tour gesture text mismatch')
        validate_segment(segment,catalog,bundle['audio'][key]['duration_s'])
    return value

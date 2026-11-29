"""Plot saved session evidence with matplotlib. No service, device or network I/O.

Rendering-only helper: /usr/bin/python3 (system Python 3.8 + existing matplotlib).
The GuideBot replay/experiment itself uses the GuideBot Conda Python 3.8.
"""
import argparse
import collections
import json
from pathlib import Path
import re
import textwrap


def generate(directory,output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.font_manager import FontProperties
    fixture=json.loads((directory/'fixture.json').read_text())
    source=Path(fixture['source'])
    events=[json.loads(l) for l in (source/'events.jsonl').read_text().splitlines()]
    font=FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
    plt.rcParams.update({'font.family':font.get_name(),'axes.unicode_minus':False,'font.size':9})
    output.mkdir(parents=True,exist_ok=True)
    # Command wall-clock fields bind exactly to each scheduled audio-relative start.
    offsets=[]
    for response in fixture['responses']:
        for command in response['commands']:
            scheduled=[s for s in response['scheduled'] if s['job_id']==command['job_id']]
            if scheduled:
                offsets.append(command['start_monotonic']-scheduled[-1]['start_s']-response['playback_elapsed'])
    if not offsets:raise ValueError('Cannot map monotonic planner clock to session clock')
    clock_offset=sorted(offsets)[len(offsets)//2]
    evidence=[]
    for response in fixture['responses']:
        rid=response['response_id'];play=response['playback_elapsed'];origin=play+clock_offset
        es=[e for e in events if e.get('response_id')==rid]
        final=next(e for e in es if e['type']=='client.alignment.final')
        anchors={a['index']:a for a in final['timestamps']}
        # text offsets are preserved by the logged provisional anchors.
        unit_offsets={a['index']:a['text_offset'] for e in es if e['type']=='client.alignment.starts' for a in e['anchors']}
        requests=[]
        for start in response['planner_requests']:
            if start['kind']!='gesture.planner_started':continue
            finish=next(e for e in response['planner_requests'] if e['kind']=='gesture.planner_result' and e['request_id']==start['request_id'])
            candidates=[c for c in response['candidates'] if c['request_id']==start['request_id']]
            requests.append(dict(id=start['request_id'],start=start['monotonic']-origin,
                end=finish['monotonic']-origin,duration=finish['total_seconds'],
                first_action=min((c['monotonic']-origin for c in candidates),default=None),
                text=response['text'][start['chunk_offset']:start['chunk_offset']+start['input_characters']]))
        actions=[]
        for candidate in response['candidates']:
            job=candidate['job_id'];name=candidate['action']
            scheduled=[s for s in response['scheduled'] if s['job_id']==job]
            if scheduled:
                timing={k:scheduled[-1][k] for k in ['start_s','arrival_s','end_s','deadline_s','core_s','hold_s']}
                basis='last_logged_schedule'
            else:
                # For rejected/unlogged windows, reconstruct using current approved assets.
                # Negative start is intentional evidence, not an admissible plan.
                asset=fixture['timing_assets'][name]
                entry,core,hold=asset['entry'],asset['core'],asset['hold']
                positions=asset['positions']
                frames=candidate['keyframes'];targets=[anchors[f['unit']]['start'] for f in frames]
                fractions=[positions[f['frame']] for f in frames]
                if len(targets)>1:core=max(core,(targets[-1]-targets[0])/(fractions[-1]-fractions[0]))
                arrival=targets[0]-fractions[0]*core;end=arrival+core+max(hold,candidate['hold_s'])
                timing=dict(start_s=arrival-entry,arrival_s=arrival,end_s=end,deadline_s=end+.1,core_s=core,hold_s=max(hold,candidate['hold_s']))
                basis='reconstructed_from_final_anchors_current_assets'
            outcome=next((s for s in response['skipped'] if s['job_id']==job),None)
            command=next((s for s in response['commands'] if s['job_id']==job),None)
            pos=unit_offsets[candidate['keyframes'][0]['unit']]
            actions.append(dict(job=job,action=name,quote=response['text'][pos:pos+12],
                timing=timing,basis=basis,returned=candidate['monotonic']-origin,
                targets=[dict(frame=f['frame'],time=timing['arrival_s']+fixture['timing_assets'][name]['positions'][f['frame']]*timing['core_s']) for f in candidate['keyframes']],
                status='executed' if command else outcome['reason'],
                submitted=command['monotonic']-origin if command else None,
                rejection_at=outcome['monotonic']-origin if outcome else None))
        overlaps=[]
        for i,action in enumerate(actions):
            if action['status']!='semantic_window_conflict':continue
            for earlier in actions[:i]:
                if earlier['status']!='executed':continue
                a=max(action['timing']['start_s'],earlier['timing']['start_s'])
                b=min(action['timing']['deadline_s'],earlier['timing']['deadline_s'])
                if b>a:overlaps.append(dict(action=action['action'],with_action=earlier['action'],start=a,end=b))
        # One horizontal row per request/action makes overlap and lost lead visible.
        labels=['文本增量到达','音频数据到达','预计语音播放']
        labels+=['Q%d 请求'%r['id'] for r in requests]
        labels+=['A%d %s'%(i+1,a['action']) for i,a in enumerate(actions)]
        fig,ax=plt.subplots(figsize=(16,max(5,1.9+.47*len(labels))))
        text_events=[e['elapsed']-play for e in es if e['type']=='response.audio_transcript.delta']
        audio_events=[e['elapsed']-play for e in es if e['type']=='response.audio.delta']
        ax.scatter(text_events,[0]*len(text_events),marker='|',color='#7c3aed',s=95)
        ax.scatter(audio_events,[1]*len(audio_events),marker='|',color='#0891b2',s=95)
        ax.broken_barh([(0,response['duration_s'])],(1.72,.56),facecolors='#cbd5e1')
        # Put aligned reply phrases directly on the playback row, without
        # pretending these model timestamps are measured speaker/DAC feedback.
        for match in re.finditer(r'[^，。！？；：、,.!?;:\n]+[，。！？；：、,.!?;:]?',response['text']):
            indices=[i for i,offset in unit_offsets.items() if match.start()<=offset<match.end() and i in anchors]
            if not indices:continue
            start=anchors[min(indices)]['start'];end=anchors[max(indices)]['end']
            ax.plot([start,start],[1.65,2.34],color='#64748b',linewidth=.6)
            words=match.group().strip()
            if end-start>=1.:
                words=words if len(words)<=12 else words[:11]+'…'
                ax.text((start+end)/2,2,words,ha='center',va='center',fontsize=6,
                        rotation=20 if len(words)>7 else 0,color='#334155')
        for i,request in enumerate(requests,3):
            ax.broken_barh([(request['start'],request['end']-request['start'])],(i-.28,.56),facecolors='#3b82f6')
            ax.text(request['end']+.06,i,'%.2fs'%request['duration'],va='center',fontsize=8)
            if request['first_action'] is not None:ax.plot(request['first_action'],i,'D',color='#111827',markersize=4)
        base=3+len(requests)
        for i,action in enumerate(actions):
            y=base+i;t=action['timing'];start=t['start_s'];end=t['end_s'];arrival=t['arrival_s']
            color='#16a34a' if action['status']=='executed' else '#ef4444'
            ax.broken_barh([(start,end-start)],(y-.28,.56),facecolors=color,alpha=.78 if action['status']=='executed' else .3,
                           edgecolors=color,linestyles='solid' if action['status']=='executed' else 'dashed')
            ax.plot(arrival,y,'|',color='#111827',markersize=16)
            ax.plot(action['returned'],y,'D',color='#111827',markersize=4)
            for target in action['targets']:ax.plot(target['time'],y,'o',color='#7c3aed',markersize=4)
            label={'executed':'已下发','intent_outside_playback_window':'负起点拒绝',
                   'semantic_plan_late_or_busy':'迟到拒绝','semantic_window_conflict':'冲突拒绝'}[action['status']]
            ax.text(end+.08,y,label,va='center',fontsize=8,color=color)
            if action['status']=='semantic_window_conflict':
                for overlap in overlaps:
                    if overlap['action']==action['action']:
                        ax.broken_barh([(overlap['start'],overlap['end']-overlap['start'])],(y-.3,.6),facecolors='#f97316',hatch='///',alpha=.7)
        ax.axvline(0,color='#475569',linestyle='--',linewidth=1)
        ax.set_yticks(range(len(labels)));ax.set_yticklabels(labels)
        ax.invert_yaxis();ax.set_xlabel('相对本轮首次播放事件的秒数；负值表示播放前')
        left=min([-1.5]+[a['timing']['start_s']-.3 for a in actions]+[r['start']-.3 for r in requests])
        ax.set_xlim(left,max(response['duration_s']+1,max((r['end']+1 for r in requests),default=0)))
        ax.xaxis.grid(True,alpha=.2);ax.set_axisbelow(True)
        ax.set_title('第%d轮：蓝=DeepSeek请求，绿=下发，红虚线=未执行计划，橙斜线=冲突\n黑菱形=完整动作对象可用；黑竖线=入口结束；紫点=关键帧目标'%response['number'],loc='left',fontsize=11,pad=14)
        fig.tight_layout();name='round-%d.png'%response['number']
        fig.savefig(str(output/name),dpi=150);plt.close(fig)
        evidence.append(dict(number=response['number'],text=response['text'],duration=response['duration_s'],
                             requests=requests,actions=actions,overlaps=overlaps,image=str(output/name)))
    write=dict(clock_mapping='median(command.start_monotonic - schedule.start_s - playback.elapsed)',
               clock_offset=clock_offset,clock_mapping_spread_ms=(max(offsets)-min(offsets))*1000,responses=evidence)
    (output/'timeline-data.json').write_text(json.dumps(write,ensure_ascii=False,indent=2))
    return write


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();generate(args.fixture,args.output)

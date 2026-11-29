"""Build a self-contained HTML timeline. No network, devices or dependencies."""
import argparse
import json
from pathlib import Path
import re

DEFAULT=Path.home()/'.local/state/guidebot/experiments/wo5jq702-stream'


def build_data(fixture_dir):
    fixture_dir=Path(fixture_dir)
    fixture=json.loads((fixture_dir/'fixture.json').read_text())
    timeline=json.loads((fixture_dir/'timeline/timeline-data.json').read_text())
    source=Path(fixture['source'])
    events=[json.loads(line) for line in (source/'events.jsonl').read_text().splitlines()]
    result=dict(version=1,time_unit='seconds',zero='each_response_first_playback_event',
        clock_mapping=timeline['clock_mapping'],clock_offset=timeline['clock_offset'],
        clock_mapping_spread_ms=timeline['clock_mapping_spread_ms'],
        source_directory=str(source),fixture=str(fixture_dir/'fixture.json'),
        raw_files=[dict(name=name,path=str(source/name),purpose=purpose) for name,purpose in [
            ('events.jsonl','文本增量、音频包到达、播放及动作事件'),
            ('alignment.jsonl','逐次及最终字级时间戳'),
            ('gesture-summary.json','按回复汇总的请求、候选、下发与拒绝'),
            ('speaker-16k.wav','已重采样及增益处理的扬声器参考录音'),
            ('audio-index.jsonl','录音样本偏移、长度与response_id对应关系'),
            ('motion-native.log','原生控制器执行日志')]],responses=[])
    for captured,plotted in zip(fixture['responses'],timeline['responses']):
        if captured['number']!=plotted['number']:raise ValueError('Response ordering mismatch')
        rid=captured['response_id'];es=[e for e in events if e.get('response_id')==rid]
        final=next(e for e in es if e['type']=='client.alignment.final')
        anchors={row['index']:row for row in final['timestamps']}
        offsets={row['index']:row['text_offset'] for e in es if e['type']=='client.alignment.starts' for row in e['anchors']}
        sentences=[]
        for match in re.finditer(r'[^。！？!?\n]+[。！？!?]?',captured['text']):
            indices=[i for i,offset in offsets.items() if match.start()<=offset<match.end() and i in anchors]
            if indices:sentences.append(dict(text=match.group().strip(),
                start=anchors[min(indices)]['start'],end=anchors[max(indices)]['end'],
                basis='final_model_alignment'))
        actions=[]
        for number,(candidate,item) in enumerate(zip(captured['candidates'],plotted['actions']),1):
            if candidate['job_id']!=item['job']:raise ValueError('Action ordering mismatch')
            action=dict(item,id='A'+str(number),request_id=candidate['request_id'],keywords=[])
            for frame,target in zip(candidate['keyframes'],action['targets']):
                offset=offsets[frame['unit']]
                nearby=re.split(r'[，。！？；：、,.!?;:\n]',captured['text'][offset:],1)[0]
                label=nearby[:8]+('…' if len(nearby)>8 else '')
                action['keywords'].append(dict(frame=frame['frame'],unit=frame['unit'],
                    text_offset=offset,text=label,time=target['time'],
                    basis='text_from_bound_unit_not_original_quote'))
            action['overlaps']=[dict(o) for o in plotted['overlaps'] if o['action']==action['action']]
            actions.append(action)
        result['responses'].append(dict(number=captured['number'],response_id=rid,text=captured['text'],
            playback_session_elapsed=captured['playback_elapsed'],duration=plotted['duration'],
            sentences=sentences,requests=plotted['requests'],actions=actions,overlaps=plotted['overlaps']))
    return result


def render(fixture_dir,output):
    data=build_data(fixture_dir);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    payload=json.dumps(data,ensure_ascii=False,indent=2)
    data['rendered_data_path']=str(output/'data.json')
    payload=json.dumps(data,ensure_ascii=False,indent=2)
    template=Path(__file__).with_name('session_timeline.html').read_text()
    if template.count('__TIMELINE_DATA__')!=1:raise ValueError('Expected one data placeholder')
    safe=payload.replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    (output/'index.html').write_text(template.replace('__TIMELINE_DATA__',safe))
    (output/'data.json').write_text(payload+'\n')
    return output/'index.html'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture',type=Path,default=DEFAULT)
    parser.add_argument('--output',type=Path,default=DEFAULT/'html-timeline')
    args=parser.parse_args();print(render(args.fixture,args.output))

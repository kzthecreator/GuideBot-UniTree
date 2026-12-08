"""Render audited question-to-response assignments, never infer success from ASR alone."""
import argparse,csv,json,statistics
from pathlib import Path

TYPES=dict(prompt_original='原问原答',follow_up='上下文追问',web='联网',human='转人工')
FIELDS=['序号','问题','类型','是否回答','回答时间（秒）','回答内容','是否完美完成任务','判定说明','回复轮次','计时方式','提前回复']


def latency(q,r,data,events):
    audio=r.get('first_audio_wall')
    if audio is None:return None,'no_audio'
    end=q['end_sample']
    observed=data['marker_walls'].get(str(q['id'])+'_end_sample')
    if end<=r['source_end'] and observed is not None:return audio-observed,'observed_marker'
    # The recording clock was paused before the end key would be reached.
    # Extrapolate that key's source-time offset from the actual input-pause
    # event, rather than including the response itself in its reference time.
    pauses=[e for e in events if e['type']=='client.input_audio_mute.commit' and
            abs(e['source_sample']-r['source_end'])<=640 and e['wall']<=audio+.1]
    if not pauses:return None,'missing_pause_reference'
    pause=max(pauses,key=lambda e:e['wall'])
    expected=pause['wall']+(end-pause['source_sample'])/16000
    return audio-expected,'extrapolated_from_input_pause'


def build(root,source):
    meta=json.loads((source/'session.json').read_text());reviews=json.loads((root/'reviewed-assignments.json').read_text())
    summaries=[];allrows=[]
    names=[p+'-'+n+'-agc-'+f for p in ['doubao','stepfun'] for n in ['none','gtcrn','dpdfnet'] for f in ['auto','vad1s']]
    names += [p+'-none-noagc-'+f for p in ['doubao','stepfun'] for f in ['auto','vad1s'] if (root/(p+'-none-noagc-'+f)/'results.json').is_file()]
    for name in names:
        path=root/name/'results.json'
        data=json.loads(path.read_text()) if path.exists() else None
        if data is None or not data['complete'] or data['error']:
            summaries.append(dict(condition=name,status='未执行' if data is None or data['source_cursor']==0 else '未完成',answered=None,mean_response_s=None,perfect=None,error=data.get('error') if data else 'user_skipped'))
            continue
        if name not in reviews:
            summaries.append(dict(condition=name,status='待审阅',answered=None,mean_response_s=None,perfect=None,error=None));continue
        review=reviews[name];events=[json.loads(l) for l in (root/name/'events.jsonl').read_text().splitlines()]
        rows=[];times=[]
        for q in meta['annotations']:
            ids=review['answers'].get(str(q['id']),[])
            replies=[next(r for r in data['rounds'] if r['id']==rid) for rid in ids]
            replies=[dict(r,text=review.get('response_text_overrides',{}).get(str(r['id']),r['text'])) for r in replies]
            answered=bool(replies and any(r['text'].strip() or r['audio_samples'] for r in replies))
            first=next((r for r in replies if r.get('first_audio_wall') is not None),None)
            dt,method=latency(q,first,data,events) if first else (None,'no_reply')
            if answered and dt is not None:times.append(dt)
            note=review.get('notes',{}).get(str(q['id']), '关键事实及上下文正确，无已发现的事实错误。' if q['id'] in review['perfect'] else '未发现针对本题的实质回答；不把同轮ASR或候选标记当作回答。')
            row=dict(zip(FIELDS,[q['id'],q['text'],TYPES[q['category']], '是' if answered else '否',
                round(dt,3) if dt is not None else '',
                '\n\n'.join('【轮{}】{}'.format(r['id'],r['text']) for r in replies),
                '是' if q['id'] in review['perfect'] else '否',note,','.join(map(str,ids)),method,'是' if dt is not None and dt<0 else '否']))
            rows.append(row);allrows.append(dict(组合=name,**row))
        with (root/name/'questions.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)
        summaries.append(dict(condition=name,status='已审阅',answered=sum(r['是否回答']=='是' for r in rows),
            mean_response_s=round(statistics.mean(times),3) if times else None,
            latency_count=len(times),perfect=len(review['perfect']),reply_rounds=len(data['rounds']),
            early_replies=sum(r['提前回复']=='是' for r in rows),error=None))
    (root/'summary.json').write_text(json.dumps(summaries,ensure_ascii=False,indent=2))
    with (root/'all-questions.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['组合']+FIELDS);w.writeheader();w.writerows(allrows)
    with (root/'summary.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['condition','status','answered','mean_response_s','perfect','latency_count','reply_rounds','early_replies','error']
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(summaries)
    return summaries


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root',type=Path);p.add_argument('--source',type=Path,required=True);a=p.parse_args()
    print(json.dumps(build(a.root,a.source),ensure_ascii=False,indent=2))


if __name__=='__main__':main()

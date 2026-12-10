#!/usr/bin/env python3
"""Read-only phase report; input-ready means successful first cloud PCM upload."""
import argparse,json
from pathlib import Path


def rows(path):
    try:lines=path.read_text().splitlines()
    except OSError:return []
    result=[]
    for line in lines:
        try:
            item=json.loads(line)
            if isinstance(item,dict):result.append(item)
        except ValueError:pass
    return result


def summarize(session):
    events=rows(session/'task-events.jsonl')
    arrivals=[e for e in events if e.get('event')=='navigation.arrived_confirmed']
    starts=[e for e in events if e.get('event')=='navigation.departure_requested']
    phases=[e for e in events if e.get('event')=='navigation.phase_finished']
    bridges=[]
    for log in session.glob('leg-*/navigation.log'):
        for record in rows(log):
            path=record.get('bridge_log')
            if path:bridges.extend(rows(Path(path)))
    result=[]
    def elapsed(a,b):
        # No cross-process subtraction of unrelated session-relative clocks.
        if 'monotonic' not in a or 'monotonic' not in b:return None
        return round(b['monotonic']-a['monotonic'],3)
    for i,arrival in enumerate(arrivals):
        bound=arrivals[i+1]['elapsed'] if i+1<len(arrivals) else float('inf')
        accepted=next((e for e in events if e.get('event')=='voice.input_ready' and arrival['elapsed']<=e['elapsed']<bound),None)
        result.append(dict(point=arrival.get('point'),kind='arrived_to_qwen_input',seconds=elapsed(arrival,accepted) if accepted else None,
            criterion='first PCM upload after cloud initialization; not announcement start',
            phases=[dict(phase=e['phase'],seconds=e['duration_s']) for e in phases if arrival['elapsed']<=e['elapsed']<bound]))
    for i,start in enumerate(starts):
        bound=starts[i+1].get('monotonic',float('inf')) if i+1<len(starts) else float('inf')
        first=next((e for e in sorted(bridges,key=lambda v:v.get('monotonic',0)) if start.get('monotonic',float('inf'))<=e.get('monotonic',0)<bound and any(e.get('velocity',[]))),None)
        translation=next((e for e in sorted(bridges,key=lambda v:v.get('monotonic',0)) if start.get('monotonic',float('inf'))<=e.get('monotonic',0)<bound and any(e.get('velocity',[])[:2])),None)
        result.append(dict(point=start.get('point'),kind='departure_request_to_command',
            first_nonzero_s=elapsed(start,first) if first else None,first_translation_s=elapsed(start,translation) if translation else None,
            criterion='hardware bridge command, not physical odometry onset'))
    return dict(session=str(session),transitions=result,missing_means='not measured or no listening/motion phase; never zero')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--logs',type=Path,required=True)
    args=p.parse_args();session=args.logs
    if (session/'session/task-events.jsonl').is_file():session=session/'session'
    print(json.dumps(summarize(session),ensure_ascii=False,indent=2))


if __name__=='__main__':main()

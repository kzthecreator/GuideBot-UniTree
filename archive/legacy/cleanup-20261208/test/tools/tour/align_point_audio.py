#!/usr/bin/env python3
"""Export existing validated offline word anchors onto the original point WAV timelines."""
import hashlib
import json
from pathlib import Path
import sys
import wave

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))


def main():
    from GuideBot.conversation.alignment.timestamps import text_units
    from GuideBot.asset_store import legacy_scene_path as scene_path
    directory=REPO/'assets/audio'
    points=json.loads((REPO/'GuideBot/task/guide/config/points.json').read_text())['points']
    for point in points:
        name=point['id'];source=scene_path(name)/'audio.wav'
        plan_path=REPO/'GuideBot/task/guide/config/motion_plans'/(name+'.json')
        plan=json.loads(plan_path.read_text());digest=hashlib.sha256(source.read_bytes()).hexdigest()
        if digest!=plan['source_sha256']:raise ValueError('Source hash mismatch: '+name)
        with wave.open(str(source)) as stream:
            if (stream.getnchannels(),stream.getsampwidth())!=(1,2):raise ValueError('Expected mono PCM16')
            rate=stream.getframerate();duration=stream.getnframes()/rate
        rows=[];text_offset=0;fulltext=''
        for segment in plan['segments']:
            text=segment['prepared']['text']
            anchors=segment['prepared']['anchors']
            units=text_units(text)
            if len(anchors)!=len(units):raise ValueError('Missing character anchors: '+name)
            for anchor,unit in zip(anchors,units):
                if anchor['text']!=unit['text'] or anchor['text_offset']!=unit['text_offset']:
                    raise ValueError('Anchor transcript mismatch: '+name)
                # Prepared anchors refer to a crop with optional inserted silence.
                start=segment['start_s']+anchor['start']-segment['prefix_s']
                if not 0<=start<duration:raise ValueError('Anchor outside source: '+name)
                rows.append(dict(text=anchor['text'],text_offset=anchor['text_offset']+text_offset,start=start))
            text_offset+=len(text);fulltext+=text
        if fulltext!=point['script']:raise ValueError('Transcript coverage mismatch: '+name)
        if any(b['start']<a['start'] for a,b in zip(rows,rows[1:])):
            raise ValueError('Nonmonotonic source anchors: '+name)
        result=dict(version=1,point_id=name,name=point['name'],audio=source.name,audio_sha256=digest,
            text=fulltext,sample_rate=rate,duration_s=duration,units=rows,
            alignment='Rebased existing validated offline FunASR word-start anchors; not a new inference',
            source_plan_sha256=hashlib.sha256(plan_path.read_bytes()).hexdigest(),
            note='Word starts are estimates. No fabricated word-end intervals. Punctuation is not spoken. Playback cursor is estimated.')
        out=scene_path(name)/'timestamps.json';temp=out.with_suffix('.json.pending')
        temp.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');temp.replace(out)
        print(name,len(rows),'word starts ->',out,flush=True)


if __name__=='__main__':main()

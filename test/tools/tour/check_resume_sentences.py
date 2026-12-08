"""Check every candidate sentence and repeated interrupts using fake devices."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from GuideBot.conversation.output import play_segment
from GuideBot.actions.catalog import Catalog
from GuideBot.task.guide.assets import load_bundle,read_pcm
from GuideBot.task.guide.doubao import DoubaoTourSession
from GuideBot.task.guide.gestures import load_gestures,validate_segment
from GuideBot.task.guide.resume import remaining_gestures


def check(config):
    bundle=load_bundle(config); segments=load_gestures(bundle)['segments']
    catalog=Catalog(); results=[]
    for point in bundle['definition']['points']:
        for index,segment in enumerate(point['segments']):
            key=segment['key']; prepared=segments[key]; pcm=read_pcm(bundle,key)
            for marker in prepared['resume_points']:
                assert marker['map_version']==2
                assert marker['source_pcm_sha256']==hashlib.sha256(pcm).hexdigest()
                session=DoubaoTourSession.__new__(DoubaoTourSession)
                session.tour=SimpleNamespace(phase='NARRATING',output_id='audio',
                    segment_index=index,point=point)
                session.resume_point=None;session.resume_segments=segments;session.bundle=bundle
                session.report=Mock();session.speaker=Mock()
                session.speaker.estimated_played_seconds.return_value=marker['start_s']+.01
                session._capture_resume_point()
                assert session.resume_point['sentence_id']==marker['sentence_id']
                assert session.resume_point['opening']==marker['opening']
                assert session.resume_point['offset_s']==marker['offset_s']
                first_log=session.report.call_args.kwargs
                # Interrupt again in the resumed preroll: never select an older
                # sentence because the new audio hasn't reached its first word.
                session.speaker.estimated_played_seconds.return_value=.005
                session._capture_resume_point()
                assert session.resume_point['sentence_id']==marker['sentence_id']
                assert session.resume_point['offset_s']==marker['offset_s']
                speaker=Mock()
                play_segment(speaker,bundle,key,'suffix',offset_s=marker['offset_s'])
                actual=b''.join(c.args[1] for c in speaker.feed.call_args_list)
                assert actual==pcm[marker['offset_samples']*2:]
                suffix=remaining_gestures(prepared,marker['offset_s'],catalog)
                validate_segment(suffix,catalog,len(actual)/48000)
                results.append(dict(sentence_id=marker['sentence_id'],opening=marker['opening'],
                    offset_s=marker['offset_s'],offset_samples=marker['offset_samples'],
                    repeated_interrupt_keeps_sentence=True,audio_suffix_matches=True,
                    remaining_actions=len(suffix['plans']),resume_log=first_log))
    return dict(status='passed',devices_started=False,checked_sentences=len(results),sentences=results)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();result=check(args.config)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print('PASS:',result['checked_sentences'],'sentences and repeated interrupts; no hardware')

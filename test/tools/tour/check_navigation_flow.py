"""Real tour PCM/plans and navigation event protocol, with all I/O mocked."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import MagicMock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from GuideBot.configuration import read_prompt
from GuideBot.tour.assets import load_bundle
from GuideBot.tour.doubao import DoubaoTourSession
from GuideBot.tour.gestures import load_gestures


class Owner:
    def __init__(self):self.owned=False;self.acquisitions=0
    def acquire(self):
        if self.owned:return False
        self.owned=True;self.acquisitions+=1;return True
    def release(self):
        was=self.owned;self.owned=False;return was


class Navigator:
    def __init__(self,notify,owner):self.notify=notify;self.tasks=[];self.finished=False;self.owner=owner
    def go_to(self,point_id,task_id):
        assert not self.owner.owned, 'Upper body must be released before navigation'
        self.tasks.append((point_id,task_id))
    def cancel(self):pass
    def finish(self):
        assert not self.owner.owned
        self.finished=True
    def deliver(self):
        point,task=self.tasks[-1]
        self.notify('arrived',point_id=point,task_id=task)


def run():
    bundle=load_bundle();gestures=load_gestures(bundle);nav=[];checked=[]
    owner=Owner()
    def factory(notify):
        value=Navigator(notify,owner);nav.append(value);return value
    with tempfile.TemporaryDirectory() as tmp,patch('GuideBot.conversation.doubao.WakeWord'),patch('GuideBot.conversation.stepfun.StreamingSpeaker'):
        s=DoubaoTourSession('offline',Path(tmp),bundle,read_prompt('tour/prompt.md'),read_prompt('tour/context_template.md'),
            doubao=dict(wake_files={},knowledge='离线验证',voice='offline',lead_ms=0),
            navigator_factory=factory,integrated=True,voice_interrupt_enabled=True,
            aec=False,agc=False,gestures=False,diagnose_audio=False)
        s.motion_runtime=owner
        def speaker_feed(*args,**kwargs):assert owner.owned, 'Acquire before narration playback'
        s.speaker.feed.side_effect=speaker_feed
        s.report=MagicMock();s.prepared_gestures=gestures;s.resume_segments=gestures['segments']
        s.gesture_enabled=True;s.gestures=MagicMock()
        def consume():
            kind,value=s.events.get_nowait();assert kind=='navigation'
            s._dispatch(value['kind'],**value['fields'])
        s._dispatch('start');n=nav[0]
        for i,point in enumerate(bundle['definition']['points']):
            assert s.tour.phase=='NAVIGATING' and not s._can_begin_question()
            assert n.tasks[-1][0]==point['id'] and len(n.tasks)==i+1
            s._dispatch('question_begin');assert s.tour.phase=='NAVIGATING'
            n.deliver();consume()
            assert s.tour.point['id']==point['id'] and s._can_begin_question()
            for j,segment in enumerate(point['segments']):
                rid=s.tour.output_id
                duration=bundle['audio'][segment['key']]['duration_s']
                s.speaker.estimated_played_seconds.return_value=duration*.55
                s._dispatch('question_begin')
                assert s.tour.interaction=='INTERRUPT_PENDING' and len(n.tasks)==i+1
                s._dispatch('playback_drained',response_id=rid)
                s._dispatch('question_finish')
                assert s.tour.phase=='NARRATING' and s.tour.segment_index==j
                assert s.tour.output_id!=rid and len(n.tasks)==i+1
                s._dispatch('playback_drained',response_id=rid)
                assert s.tour.segment_index==j
                s._dispatch('playback_drained',response_id=s.tour.output_id)
                checked.append(dict(point=point['id'],segment=j,interruption_resume=True))
        assert s.tour.phase=='FINISHING' and n.finished
        assert not s._can_begin_question()
        n.notify('navigation_finished');consume()
        assert s.tour.phase=='COMPLETED'
        assert owner.acquisitions==3 and not owner.owned
        assert [p for p,t in n.tasks]==[p['id'] for p in bundle['definition']['points']]
    return dict(ok=True,points=len(n.tasks),segments=len(checked),bundle_id=bundle['definition']['bundle_id'],
                checked=checked,cloud=False,hardware=False,io='mocked')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output');args=p.parse_args()
    report=run()
    if args.output:Path(args.output).write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!='checked'},ensure_ascii=False))

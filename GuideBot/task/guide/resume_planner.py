"""Pure experimental tour context/resume function over immutable word timestamps."""
import hashlib
import json
import math
from pathlib import Path
import re
import uuid

PUNCTUATION = re.compile(r'[，,。！？!?；;：:、]+[”’」』）】\"\']*\s*')



class ResumePlanner:
    def __init__(self, timestamp_file, audio_file=None):
        path=Path(timestamp_file)
        self.data=json.loads(path.read_text())
        self.text=self.data['text'];self.units=self.data['units']
        audio=Path(audio_file) if audio_file else path.parent/self.data['audio']
        if hashlib.sha256(audio.read_bytes()).hexdigest()!=self.data['audio_sha256']:
            raise ValueError('Audio hash differs from timestamp source')
        last=-1
        last_start=-1.
        for unit in self.units:
            if not (isinstance(unit['text_offset'],int) and unit['text_offset']>last and
                    math.isfinite(unit['start']) and last_start<=unit['start']<self.data['duration_s']
                    and unit['start']>=0):
                raise ValueError('Invalid word timestamp')
            last=unit['text_offset']
            last_start=unit['start']
        offsets=[0]+[m.end() for m in PUNCTUATION.finditer(self.text)]
        self.boundaries={}
        for offset in offsets:
            following=next((u for u in self.units if u['text_offset']>=offset),None)
            if following is None:continue
            offset=following['text_offset']
            ident='{}:{}'.format(self.data['point_id'],offset)
            self.boundaries[ident]=dict(boundary_id=ident,text_offset=offset,
                audio_offset_s=following['start'],next_text=self.text[offset:offset+48])
        self.interruption_id=None;self.selected=None;self.context_read=False

    def interrupt(self, played_s):
        if isinstance(played_s,bool) or not isinstance(played_s,(int,float)) or not math.isfinite(played_s):
            raise ValueError('Invalid playhead')
        self.played_s=min(max(0.,played_s),self.data['duration_s'])
        self.interruption_id=uuid.uuid4().hex;self.selected=None;self.context_read=False
        # The cache has word starts, not measured word ends; include the interrupted unit.
        spoken=[u for u in self.units if u['start']<=self.played_s]
        end=spoken[-1]['text_offset']+len(spoken[-1]['text']) if spoken else 0
        self.prefix=self.text[:end]
        return self.interruption_id

    def previous_boundary(self):
        if self.interruption_id is None:
            raise ValueError('No active interruption')
        boundary=max((b for b in self.boundaries.values() if b['audio_offset_s']<=self.played_s),
                     key=lambda b:b['audio_offset_s'], default=None)
        if boundary is None:
            boundary=min(self.boundaries.values(),key=lambda b:b['audio_offset_s'])
        return dict(boundary)

    def call(self, action, interruption_id, boundary_id=None, resume_text=None):
        if not self.interruption_id or interruption_id!=self.interruption_id:
            return dict(ok=False,error='stale_interruption')
        if action=='context':
            self.context_read=True
            return dict(ok=True,interruption_id=self.interruption_id,point_id=self.data['point_id'],
                spoken_prefix=self.prefix)
        if action!='plan':return dict(ok=False,error='unknown_action')
        if not self.context_read:return dict(ok=False,error='read_context_first')
        if resume_text is not None:
            if boundary_id is not None or not isinstance(resume_text,str) or not resume_text.strip():
                return dict(ok=False,error='invalid_resume_text')
            matches=[m.start() for m in re.finditer('(?='+re.escape(resume_text)+')',self.text)]
            if not matches:return dict(ok=False,error='text_not_found')
            if len(matches)!=1:return dict(ok=False,error='ambiguous_text',hint='提供更长的原文以唯一定位')
            boundary_id=next((key for key,b in self.boundaries.items() if b['text_offset']==matches[0]),None)
            if boundary_id is None:return dict(ok=False,error='not_punctuation_boundary')
        if boundary_id not in self.boundaries:return dict(ok=False,error='unknown_boundary')
        if self.boundaries[boundary_id]['audio_offset_s']>self.played_s:
            return dict(ok=False,error='future_boundary',hint='续播起点必须位于已讲位置之前')
        self.selected=dict(self.boundaries[boundary_id])
        return dict(ok=True,interruption_id=self.interruption_id,**self.selected)

    def cancel(self):
        self.interruption_id=None;self.selected=None;self.context_read=False

"""Pure experimental tour context/resume function over immutable word timestamps."""
import hashlib
import json
import math
from pathlib import Path
import re
import uuid

PUNCTUATION = re.compile(r'[，,。！？!?；;：:、]+[”’」』）】\"\']*\s*')
SEMANTIC_FIELDS = ('topic_id', 'topic_name', 'transition_type', 'opening_role', 'bridge_hint')



class ResumePlanner:
    def __init__(self, timestamp_file, audio_file=None, *, cuts_file=None):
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
        self.hybrid = cuts_file is not None
        if self.hybrid:
            self.boundaries = self._approved_boundaries(cuts_file)
        self.interruption_id=None;self.selected=None;self.context_read=False

    def _approved_boundaries(self, path):
        source = json.loads(Path(path).read_text(encoding='utf-8'))
        if source['audio_sha256'] != self.data['audio_sha256']:
            raise ValueError('Approved resume cuts do not match the scene recording')
        boundaries = {}
        last_offset = last_sample = last_start = -1
        for row in source['cuts']:
            offset, sample, start = row['text_offset'], row['sample'], row['start_s']
            opening = row['opening']
            if (type(offset) is not int or not last_offset < offset < len(self.text)
                    or not opening or not self.text.startswith(opening, offset)
                    or type(sample) is not int or not last_sample < sample
                    or not last_start < start < self.data['duration_s']
                    or not 0 <= sample <= round(start * 24000)):
                raise ValueError('Invalid approved resume cut')
            ident = f"{self.data['point_id']}:{offset}"
            boundaries[ident] = dict(boundary_id=ident, text_offset=offset,
                                     audio_offset_s=sample / 24000, eligible_s=max(start, sample / 24000),
                                     next_text=self.text[offset:offset + 48],
                                     sentence_id=row['sentence_id'], offset_samples=sample,
                                     selection_reason=row['reason'])
            if any(field in row for field in SEMANTIC_FIELDS):
                if row.get('safe_to_resume') is not True or not all(
                        isinstance(row.get(field), str) and row[field].strip() for field in SEMANTIC_FIELDS):
                    raise ValueError('Invalid approved resume cut semantics')
                boundaries[ident].update({field: row[field] for field in SEMANTIC_FIELDS})
                boundaries[ident]['safe_to_resume'] = True
            last_offset, last_sample, last_start = offset, sample, start
        if not boundaries or next(iter(boundaries.values()))['offset_samples'] != 0:
            raise ValueError('Approved resume cuts must include the recording start')
        return boundaries

    def available_boundaries(self):
        return [b for b in self.boundaries.values()
                if self.minimum_offset <= b['audio_offset_s']
                and b.get('eligible_s', b['audio_offset_s']) <= self.played_s]

    def interrupt(self, played_s, *, resume_from=0.0):
        if isinstance(played_s,bool) or not isinstance(played_s,(int,float)) or not math.isfinite(played_s):
            raise ValueError('Invalid playhead')
        self.played_s=min(max(0.,played_s),self.data['duration_s'])
        self.minimum_offset = resume_from if self.hybrid else 0.0
        self.interruption_id=uuid.uuid4().hex;self.selected=None;self.context_read=False
        # The cache has word starts, not measured word ends; include the interrupted unit.
        spoken=[u for u in self.units if u['start']<=self.played_s]
        end=spoken[-1]['text_offset']+len(spoken[-1]['text']) if spoken else 0
        self.prefix=self.text[:end]
        return self.interruption_id

    def previous_boundary(self):
        if self.interruption_id is None:
            raise ValueError('No active interruption')
        available = self.available_boundaries()
        if available:
            boundary = max(available, key=lambda b: b['audio_offset_s'])
        else:
            boundary = next(b for b in self.boundaries.values()
                            if b['audio_offset_s'] >= self.minimum_offset)
        return dict(boundary)

    def call(self, action, interruption_id, boundary_id=None, resume_text=None):
        if not self.interruption_id or interruption_id!=self.interruption_id:
            return dict(ok=False,error='stale_interruption')
        if action=='context':
            self.context_read=True
            result = dict(ok=True, interruption_id=self.interruption_id,
                          point_id=self.data['point_id'], spoken_prefix=self.prefix)
            if self.hybrid:
                boundary = self.previous_boundary()
                result['recommended_resume_text'] = boundary['next_text']
                result.update({field: boundary[field] for field in SEMANTIC_FIELDS if field in boundary})
                if 'topic_name' in boundary:
                    result['resume_topic'] = boundary['topic_name']
            return result
        if action!='plan':return dict(ok=False,error='unknown_action')
        if not self.context_read:return dict(ok=False,error='read_context_first')
        if resume_text is not None:
            if boundary_id is not None or not isinstance(resume_text,str) or not resume_text.strip():
                return dict(ok=False,error='invalid_resume_text')
            if self.hybrid and resume_text == self.previous_boundary()['next_text']:
                self.selected = self.previous_boundary()
                return dict(ok=True, interruption_id=self.interruption_id, **self.selected)
            matches=[m.start() for m in re.finditer('(?='+re.escape(resume_text)+')',self.text)]
            if not matches:return dict(ok=False,error='text_not_found')
            if len(matches)!=1:return dict(ok=False,error='ambiguous_text',hint='提供更长的原文以唯一定位')
            boundary_id=next((key for key,b in self.boundaries.items() if b['text_offset']==matches[0]),None)
            if boundary_id is None:return dict(ok=False,error='not_punctuation_boundary')
        if boundary_id not in self.boundaries:return dict(ok=False,error='unknown_boundary')
        boundary = self.boundaries[boundary_id]
        if boundary.get('eligible_s', boundary['audio_offset_s']) > self.played_s:
            return dict(ok=False,error='future_boundary',hint='续播起点必须位于已讲位置之前')
        if boundary['audio_offset_s'] < self.minimum_offset:
            return dict(ok=False, error='before_previous_resume')
        self.selected = self.previous_boundary() if self.hybrid else dict(boundary)
        return dict(ok=True,interruption_id=self.interruption_id,**self.selected)

    def cancel(self):
        self.interruption_id=None;self.selected=None;self.context_read=False

"""Build an independent resume-cut candidate; never edit audio or start devices.

Only optional resume-point metadata is added. Original anchors/action plans,
PCM and production configuration must remain byte-for-byte unchanged.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys
import wave

import numpy as np

REPO = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(REPO), str(REPO/'test/experiments/gesture_from_audio')]
from GuideBot.actions.catalog import Catalog
from GuideBot.actions.timing import compile_intent
from GuideBot.task.guide.assets import CONFIG, asset_root, load_bundle, read_pcm
from GuideBot.task.guide.gestures import load_gestures, validate_segment
from GuideBot.task.guide.registration import atomic_json, prepare
from GuideBot.task.guide.resume import sentence_start, remaining_gestures
from GuideBot.task.guide.resume_points import sentence_spans
from complete_plan import native_validate

FRAME = 120  # 5ms, at the immutable 24kHz PCM rate.
RMS_LIMIT = 120
PEAK_LIMIT = 700
MIN_PAUSE_S = .04


def quiet_intervals(pcm):
    values = np.frombuffer(pcm, dtype='<i2').astype(np.float64)
    frames = values[:len(values)//FRAME*FRAME].reshape(-1, FRAME)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    peaks = np.max(np.abs(frames), axis=1)
    quiet = (rms <= RMS_LIMIT) & (peaks <= PEAK_LIMIT)
    result = []
    start = None
    for index in range(len(quiet)+1):
        if index < len(quiet) and quiet[index]:
            if start is None:
                start = index
        elif start is not None:
            if (index-start)*FRAME/24000 >= MIN_PAUSE_S-1e-8:
                result.append((start*FRAME/24000, index*FRAME/24000))
            start = None
    return result


def choose_pause(anchors, offset, quiet):
    index = next(i for i,a in enumerate(anchors) if a['text_offset'] >= offset)
    previous = anchors[index-1]['start']
    estimate = anchors[index]['start']
    following = anchors[index+1]['start'] if index+1 < len(anchors) else estimate+.6
    low = max(previous+.06, estimate-.45)
    high = estimate+.85
    choices = [(a,b) for a,b in quiet if low <= a <= high and b <= estimate+1.0]
    if not choices:
        return None, estimate, 'no_reliable_pause'
    nearby = [r for r in choices if r[0] <= min(following-.02, estimate+.6)]
    selected = max(nearby or choices, key=lambda r:r[1]-r[0])
    review = ('extended_search' if selected[0] > min(following-.02, estimate+.6)
              else 'standard_search')
    return selected, estimate, review


def pcm_file(path):
    with wave.open(str(path), 'rb') as source:
        assert source.getframerate() == 24000 and source.getnchannels() == 1
        assert source.getsampwidth() == 2
        return source.readframes(source.getnframes())


def build(output, speech_review=None):
    output.mkdir(parents=True, exist_ok=True)
    config = output/'config'
    (config/'motion_plans').mkdir(parents=True, exist_ok=True)
    bundle = load_bundle()
    verified = None
    if speech_review is not None:
        evidence = json.loads(speech_review.read_text())
        assert evidence['production_bundle_id'] == bundle['definition']['bundle_id']
        assert all(r['verified'] for r in evidence['boundaries']), 'Unresolved sentence identities'
        verified = {r['id']:r for r in evidence['boundaries']}
        shutil.copy2(speech_review, output/'speech-review.json')
    gestures = load_gestures(bundle)
    if gestures is None:
        raise ValueError('Production tour has no prepared gestures')
    paths = list(CONFIG.rglob('*.json')) + list(bundle['path'].rglob('*'))
    hashes = {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if p.is_file()}
    atomic_json(output/'production-hashes.json', hashes)
    for name in ['points.json','speech.json']:
        shutil.copy2(CONFIG/name, config/name)
    catalog = Catalog()
    reviews, summaries = [], []
    total_checked = 0
    for point in bundle['definition']['points']:
        name = point['id']
        destination = output/name
        destination.mkdir(exist_ok=True)
        plan = json.loads((CONFIG/'motion_plans'/(name+'.json')).read_text())
        original_plan = copy.deepcopy(plan)
        anchors, pcm = [], b''
        segments = []
        char_offset = 0
        for index, segment in enumerate(point['segments']):
            start = len(pcm)/48000
            source = gestures['segments'][segment['key']]
            chunk = read_pcm(bundle, segment['key'])
            pcm += chunk
            anchors.extend(dict(a, text_offset=a['text_offset']+char_offset,
                                start=a['start']+start) for a in source['anchors'])
            segments.append(dict(index=index, key=segment['key'], start_s=start,
                                 end_s=len(pcm)/48000, text_start=char_offset,
                                 text_end=char_offset+len(segment['text']), prepared=source))
            char_offset += len(segment['text'])
        spans = sentence_spans(point['script'])
        assert ''.join(s['text'] for s in spans) == point['script']
        pauses = quiet_intervals(pcm)
        for info, target in zip(segments, plan['segments']):
            prepared = target['prepared']
            first = sentence_spans(prepared['text'])[0]
            prepared['resume_points'] = [dict(text_offset=0, start_s=0., offset_s=0.,
                opening=first['text'].strip(), kind='segment_start')]
        for boundary_number, span in enumerate(spans[1:], 1):
            offset = span['start']
            info = next(s for s in segments if s['text_start'] <= offset < s['text_end'])
            local_offset = offset-info['text_start']
            selected, estimate, review = choose_pause(anchors, offset, pauses)
            identity = name+'-'+str(boundary_number)
            if verified is not None and local_offset:
                check = verified[identity]
                assert check['opening'] == span['text'].strip()
                selected = tuple(check['selected']['quiet'])
                review = 'asr_prefix_cross_checked'
            source = info['prepared']
            old_cut, old_opening = sentence_start(source['text'],source['anchors'],
                estimate-info['start_s']+.001, pcm[round(info['start_s']*24000)*2:round(info['end_s']*24000)*2])
            prepared = plan['segments'][info['index']]['prepared']
            row = dict(id=name+'-'+str(boundary_number), point=name, segment=info['index'],
                text_offset=offset, segment_text_offset=local_offset, opening=span['text'].strip(),
                original_estimate_s=estimate, original_cut_s=info['start_s']+old_cut,
                original_opening=old_opening, search_review=review)
            if local_offset == 0:
                row.update(status='existing_segment_start', cut_s=info['start_s'],
                           candidate_opening=span['text'].strip(), quiet=None)
            elif selected is not None and selected[0] >= info['start_s'] and selected[1] <= info['end_s']:
                begin,end = selected
                cut = round((begin+end)/2*24000)/24000
                # No arbitrary 250ms preroll: start inside this observed quiet interval.
                prepared['resume_points'].append(dict(text_offset=local_offset,
                    start_s=end-info['start_s'], offset_s=cut-info['start_s'],
                    opening=span['text'].strip(), quiet_start_s=begin-info['start_s'],
                    quiet_end_s=end-info['start_s'], kind='acoustic_pause', review=review))
                row.update(status='acoustic_pause', cut_s=cut, candidate_opening=span['text'].strip(),
                           quiet=[begin,end], pause_s=end-begin)
            else:
                if verified is not None:
                    raise ValueError('Complete map has no in-segment cut: '+identity)
                previous = prepared['resume_points'][-1]
                row.update(status='fallback_previous_safe', cut_s=info['start_s']+previous['offset_s'],
                    candidate_opening=previous['opening'], quiet=None,
                    reason='No reliable pause in the bounded acoustic search; repeat from previous safe sentence')
            reviews.append(row)
            if verified is not None:
                row['speech_verified'] = True
                row['recognized'] = verified[identity].get('selected',{}).get('recognized','')
                row['was_missing'] = identity in {'point_2-1','point_2-10','point_2-11',
                    'point_2-13','point_2-14','point_2-17','point_2-18'}
        if verified is not None:
            for info,target in zip(segments,plan['segments']):
                markers = target['prepared']['resume_points']
                digest = hashlib.sha256(pcm[round(info['start_s']*24000)*2:round(info['end_s']*24000)*2]).hexdigest()
                assert [m['text_offset'] for m in markers] == [s['start'] for s in sentence_spans(target['prepared']['text'])]
                for marker in markers:
                    marker.update(map_version=2,
                        sentence_id=f"{name}:{info['index']}:{marker['text_offset']}",
                        offset_samples=round(marker['offset_s']*24000), source_pcm_sha256=digest,
                        selection_reason='independent_segment_start' if marker['text_offset']==0 else 'acoustic_pause_and_exact_asr_prefix')
        # No waveform, word anchor, action, hold, source crop or sample is edited.
        for source,target,info in zip(original_plan['segments'],plan['segments'],segments):
            original = {k:v for k,v in target['prepared'].items() if k != 'resume_points'}
            assert original == source['prepared']
            assert {k:v for k,v in source.items() if k != 'prepared'} == {k:v for k,v in target.items() if k != 'prepared'}
            validate_segment(target['prepared'],catalog,info['end_s']-info['start_s'])
            for marker in target['prepared']['resume_points']:
                cut, opening = sentence_start(target['prepared']['text'],target['prepared']['anchors'],
                    marker['start_s']+.001,resume_points=target['prepared']['resume_points'])
                assert cut == marker['offset_s'] and opening == marker['opening']
                suffix = remaining_gestures(target['prepared'],cut,catalog)
                validate_segment(suffix,catalog,info['end_s']-info['start_s']-cut)
                total_checked += 1
        plan['notes'] = ['独立续讲切点候选，未替换正式版。','不生成、不修改录音，不补静音；100个原动作及时间保持。',
            '每句独立切点，离线ASR前缀交叉检查；不允许缺句后跨句回退，仍待核听首字。' if verified is not None else '无可靠句间静音的位置回退前一个安全句首，详见边界审阅表。']
        atomic_json(config/'motion_plans'/(name+'.json'),plan)
        actions = []
        for info,target in zip(segments,plan['segments']):
            a = target['prepared']['anchors']
            for intent in target['prepared']['plans']:
                timing = compile_intent(catalog.assets[intent['action']],intent['keyframes'],
                                        {r['index']:r for r in a},intent['hold_s'])
                actions.append(dict(action=intent['action'],**{
                    key:value+info['start_s'] if key in ['start_s','arrival_s','end_s','deadline_s'] else value
                    for key,value in timing.items()}))
        steps = [dict(type=catalog.assets['B_Neutral_Rest']['entry']['type'],name='B_Neutral_Rest',
                      transition_ms=1,hold_ms=max(0,round(actions[0]['start_s']*1000)-1))]
        for index,action in enumerate(actions):
            next_start = actions[index+1]['start_s'] if index+1<len(actions) else action['end_s']
            step = dict(type=catalog.assets[action['action']]['entry']['type'],name=action['action'],
                        transition_ms=round(action['transition_s']*1000),
                        hold_ms=round((next_start-action['start_s']-action['transition_s']-action['core_s'])*1000))
            if action['core_s']:
                step['duration_ms'] = round(action['core_s']*1000)
            assert step['hold_ms'] >= 0
            steps.append(step)
        sequence = dict(sequence_name=name+'_resume_cuts_only',preserve_transition=True,steps=steps)
        native_validate(sequence,destination)
        atomic_json(destination/'actions.json',actions)
        atomic_json(destination/'sequence.json',sequence)
        summaries.append(dict(point=name,duration_s=len(pcm)/48000,actions=len(actions),sentences=len(spans),
            resume_points=sum(len(s['prepared']['resume_points']) for s in plan['segments']),
            fallback_boundaries=sum(r['point']==name and r['status']=='fallback_previous_safe' for r in reviews)))
        print(name,summaries[-1],flush=True)
    prepare(config)
    candidate = load_bundle(config)
    candidate_gestures = load_gestures(candidate)
    for a,b in zip(bundle['definition']['points'],candidate['definition']['points']):
        for old,new in zip(a['segments'],b['segments']):
            assert read_pcm(bundle,old['key']) == read_pcm(candidate,new['key'])
            assert bundle['audio'][old['key']]['sha256'] == candidate['audio'][new['key']]['sha256']
    for path,expected in hashes.items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == expected, path
    assert load_bundle()['definition']['bundle_id'] == bundle['definition']['bundle_id']
    report = dict(status='independent_candidate_needs_listening_review',config=str(config),
        production_bundle_id=bundle['definition']['bundle_id'],candidate_bundle_id=candidate['definition']['bundle_id'],
        audio_unchanged=True,actions_and_times_unchanged=True,added_silence_s=0,
        generated_audio=False,devices_started=False,points=summaries,boundaries=reviews,
        checked_resume_points=total_checked,selection=dict(frame_ms=5,rms_limit=RMS_LIMIT,
        peak_limit=PEAK_LIMIT,min_quiet_s=MIN_PAUSE_S,max_extended_search_s=.85),
        note='Quiet intervals are acoustic candidates, not independent ASR phonetic verification. Review marked boundaries before deployment.')
    if verified is not None:
        report.update(complete_sentence_map=True, cross_sentence_fallback=False,
            speech_review='speech-review.json',
            note='Every sentence has a cut. Independent offline ASR exact opening-prefix check passed; no phonetic timestamps or human listening certification. Production unchanged.')
    atomic_json(output/'report.json',report)
    print('Candidate ready; production unchanged:',config,flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=asset_root()/'candidates/sentence-resume-cuts-20261204')
    parser.add_argument('--speech-review',type=Path,help='Require complete, independently ASR cross-checked cuts')
    args=parser.parse_args()
    build(args.output.expanduser().resolve(),args.speech_review)


if __name__=='__main__':
    main()

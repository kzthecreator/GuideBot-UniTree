"""Build session-local clips using the recording's approved sentence cuts."""
import hashlib
import json
import wave

from GuideBot.actions.catalog import Catalog
from GuideBot.task.guide.departure import MARKER
from GuideBot.task.guide.gestures import validate_segment


def clip_scene(asset, directory, *, departure):
    source = asset['path']
    data = json.loads((source / 'timestamps.json').read_text())
    cuts = json.loads((source / 'resume_cuts.json').read_text())
    if cuts['audio_sha256'] != asset['manifest']['audio_sha256']:
        raise ValueError('Fast narration cuts do not match the recording')
    first, second = cuts['cuts'][:2]
    if departure:
        tail = next(row for row in cuts['cuts'] if row['opening'] == MARKER)
    spans = [(first, second['text_offset'], second['sample'])]
    if departure:
        with wave.open(str(asset['audio'])) as original:
            spans.append((tail, len(data['text']), original.getnframes()))
    return clip_spans(asset, directory, data, cuts, spans)


def clip_consultation(asset, directory):
    """Keep the sandbox introduction and the final invitation to ask questions."""
    data = asset['timestamps']
    text = data['text']
    opening_end = text.index('。') + 1
    invitation = '现在，请您向我提问。'
    if not text.endswith(invitation):
        raise ValueError('Fast sandbox narration requires the closing question invitation')
    invitation_start = len(text) - len(invitation)
    starts = {unit['text_offset']: unit['start'] for unit in data['units']}
    with wave.open(str(asset['audio'])) as original:
        rate = original.getframerate()
        end_frame = original.getnframes()
    opening = dict(text_offset=0, sample=0, start_s=0.)
    tail = dict(text_offset=invitation_start,
                sample=round((starts[invitation_start] - .08) * rate),
                start_s=starts[invitation_start])
    spans = [(opening, opening_end, round((starts[opening_end] - .08) * rate)),
             (tail, len(text), end_frame)]
    return clip_spans(asset, directory, data, {}, spans)


def clip_spans(asset, directory, data, cuts, spans):
    directory.mkdir(parents=True, exist_ok=True)
    audio = directory / 'audio.wav'
    actions = asset['actions']
    timings = []
    validate_segment(actions, Catalog(), timings=timings)
    text, units, anchors, plans, clip_cuts = '', [], [], [], []
    frames = 0
    with wave.open(str(asset['audio']), 'rb') as original, wave.open(str(audio), 'wb') as output:
        output.setparams(original.getparams())
        for cut, end_text, end_frame in spans:
            start_text, start_frame = cut['text_offset'], cut['sample']
            shift = (frames - start_frame) / 24000
            last_sample_s = (frames + end_frame - start_frame - 1) / 24000
            clip_cuts.append(dict(cut, text_offset=len(text), sample=frames,
                                  start_s=cut['start_s'] + shift))
            indexes = {}
            for anchor in actions['anchors']:
                if start_text <= anchor['text_offset'] < end_text:
                    index = anchor['index']
                    indexes[index] = len(anchors)
                    anchors.append(dict(anchor, index=len(anchors),
                                        text_offset=len(text) + anchor['text_offset'] - start_text,
                                        start=min(last_sample_s, max(frames / 24000, anchor['start'] + shift))))
            for unit in data['units']:
                if start_text <= unit['text_offset'] < end_text:
                    units.append(dict(unit, text_offset=len(text) + unit['text_offset'] - start_text,
                                      start=min(last_sample_s, max(frames / 24000, unit['start'] + shift))))
            for plan, timing in zip(actions['plans'], timings):
                if (timing['start_s'] >= start_frame / 24000
                        and timing['deadline_s'] <= end_frame / 24000
                        and all(row['unit'] in indexes for row in plan['keyframes'])):
                    plans.append(dict(plan, keyframes=[dict(row, unit=indexes[row['unit']])
                                                       for row in plan['keyframes']]))
            text += data['text'][start_text:end_text]
            original.setpos(start_frame)
            output.writeframes(original.readframes(end_frame - start_frame))
            frames += end_frame - start_frame
    duration = frames / 24000
    prepared = dict(text=text, anchors=anchors, plans=plans)
    validate_segment(prepared, Catalog(), duration)
    checksum = hashlib.sha256(audio.read_bytes()).hexdigest()
    timestamps = dict(data, text=text, units=units, duration_s=duration,
                      audio=audio.name, audio_sha256=checksum)
    (directory / 'timestamps.json').write_text(json.dumps(timestamps))
    (directory / 'resume_cuts.json').write_text(json.dumps(dict(
        cuts, cuts=clip_cuts, audio_sha256=checksum)))
    return dict(asset, path=directory, audio=audio, text=text, actions=prepared,
                timestamps=timestamps, manifest=dict(asset['manifest'], audio_sha256=checksum))

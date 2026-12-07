"""Reinterpret this operator-confirmed legacy Enter sequence, without changing raw data."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import wave

RATE = 16000


def reinterpret(session, first_audio_elapsed=0):
    """0..key1 = Q1; key2..key3 = Q2; ...; key38..key39 = Q20."""
    old = session['annotations']
    if len(old) != 20 or [r['id'] for r in old] != list(range(1, 21)):
        raise ValueError('Expected 20 ordered legacy annotations')
    rows = []
    previous = 0
    for i, row in enumerate(old):
        start = old[i-1]['end_sample'] if i else 0
        end = row['start_sample']
        if not previous <= start < end <= session['samples']:
            raise ValueError('Legacy keypresses do not form valid ordered segments')
        repaired = {k:v for k,v in row.items() if not k.startswith('clip') and
                    k not in {'speech_start_in_clip_s', 'speech_end_in_clip_s'}}
        repaired.update(start_sample=start, end_sample=end,
            start_elapsed=old[i-1]['end_elapsed'] if i else first_audio_elapsed,
            end_elapsed=row['start_elapsed'], end_reason='operator_confirmed_legacy_enter',
            original_start_sample=row['start_sample'], original_end_sample=row['end_sample'],
            status='complete', timing_source='operator_confirmed_reinterpretation', verbatim_verified=False)
        rows.append(repaired)
        previous = end
    return rows


def repair(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    session_path = source/'session.json'
    original = json.loads(session_path.read_text(encoding='utf-8'))
    with (source/'capture-index.jsonl').open() as index:
        first = json.loads(index.readline())
    rows = reinterpret(original, first['received_elapsed']-first['samples']/RATE)
    with wave.open(str(source/'microphone-16k.wav'), 'rb') as raw:
        if raw.getframerate() != RATE or raw.getnchannels() != 1 or raw.getnframes() != original['samples']:
            raise ValueError('Source WAV and metadata do not agree')
        output.mkdir(parents=True, exist_ok=False, mode=0o700)
        (output/'clips').mkdir()
        for row in rows:
            a, b = max(0, row['start_sample']-4800), min(raw.getnframes(), row['end_sample']+8000)
            name = 'clips/question-{:02d}.wav'.format(row['id'])
            raw.setpos(a)
            with wave.open(str(output/name), 'wb') as clip:
                clip.setparams((1, 2, RATE, 0, 'NONE', ''))
                clip.writeframes(raw.readframes(b-a))
            row.update(clip=name, clip_start_sample=a, clip_end_sample=b,
                speech_start_in_clip_s=(row['start_sample']-a)/RATE,
                speech_end_in_clip_s=(row['end_sample']-a)/RATE)
    value = dict(original, annotations=rows, state='recovered_annotations',
        source_directory=str(source), source_session_sha256=hashlib.sha256(session_path.read_bytes()).hexdigest(),
        audio_path=str(source/'microphone-16k.wav'), raw_8ch_path=str(source/'microphone-8ch-16k.wav'),
        source_capture_error=original.get('error'),
        reinterpretation='Operator confirmed: audio sample 0 starts Q1; legacy start presses end current question; legacy end presses start next question. Final extra press is not used.',
        submission_rule='End labels are for audit/latency only, never for VAD or cloud submission')
    (output/'session.json').write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    with (output/'corrected-boundaries.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['id', 'text', 'start_s', 'end_s', 'duration_s'])
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(id=row['id'], text=row['text'], start_s=row['start_sample']/RATE,
                end_s=row['end_sample']/RATE, duration_s=(row['end_sample']-row['start_sample'])/RATE))
    return value


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    result = repair(args.source, args.output)
    print('Saved {} corrected annotations: {}'.format(len(result['annotations']), args.output.resolve()))


if __name__ == '__main__':
    main()

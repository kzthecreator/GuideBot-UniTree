"""Offline ASR cross-check of acoustic sentence cuts; no device/cloud I/O.

Recognition of a short suffix is evidence for the sentence identity, not a
phonetic forced alignment or a substitute for listening to the first syllable.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

import numpy as np
from scipy.signal import resample_poly
import sherpa_onnx

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))
from GuideBot.task.guide.assets import load_bundle, read_pcm
from test.tools.tour.narration.prepare_resume_cuts import quiet_intervals


def normalize(text):
    # Narrow, documented ASR spelling equivalences, not arbitrary fuzzy edits.
    # Keep character order/length so a missing first syllable cannot pass.
    text = text.replace('钛芯','泰新').replace('量引','亮影').replace('华音','华阴').replace('同址','同指')
    def number(match):
        raw=match.group()
        n=int(raw)
        if len(raw)==2 and 10<=n<100:
            return ('' if n<20 else '零一二三四五六七八九'[n//10])+'十'+('零一二三四五六七八九'[n%10] if n%10 else '')
        return raw
    text=re.sub(r'\d+',number,text).replace('两','二')
    digits = str.maketrans('0123456789', '零一二三四五六七八九')
    return ''.join(re.findall(r'[\u3400-\u9fffA-Za-z]', text.translate(digits))).lower()


def prefix_match(expected, actual):
    expected, actual = normalize(expected), normalize(actual)
    # Exact opening: do not accept an occurrence later in the suffix, which
    # would conceal a previous word/sentence or an omitted initial character.
    return len(expected) >= 4 and actual.startswith(expected[:min(6, len(expected))])


def verify(report_path, model, destination):
    report = json.loads(report_path.read_text())
    bundle = load_bundle()
    assert bundle['definition']['bundle_id'] == report['production_bundle_id']
    recognizer = sherpa_onnx.OfflineRecognizer.from_paraformer(
        paraformer=str(model/'model.int8.onnx'), tokens=str(model/'tokens.txt'), num_threads=2)
    audio = {p['id']: b''.join(read_pcm(bundle, s['key']) for s in p['segments'])
             for p in bundle['definition']['points']}
    pauses = {k: quiet_intervals(v) for k,v in audio.items()}
    output = dict(production_bundle_id=report['production_bundle_id'],
                  model=str(model), model_sha256=hashlib.sha256((model/'model.int8.onnx').read_bytes()).hexdigest(),
                  method='normalized_six_character_suffix_prefix; explicit homophone and number equivalences; no phonetic timestamps',
                  spelling_equivalences=['钛芯=泰新','量引=亮影','华音=华阴','同址=同指','两=二','two-digit cardinal numbers'], boundaries=[])
    for row in report['boundaries']:
        name = row['point']; pcm = audio[name]
        if row['status'] == 'existing_segment_start':
            output['boundaries'].append(dict(id=row['id'], kind='segment_start', verified=True))
            continue
        estimate = row['original_estimate_s']
        options = [(a,b) for a,b in pauses[name] if abs((a+b)/2-estimate) <= 3]
        options.sort(key=lambda ab: abs((ab[0]+ab[1])/2-estimate))
        # First test the previous candidate as well, to detect wrong existing
        # acoustic choices instead of checking only the seven missing rows.
        if row.get('quiet'):
            old = tuple(row['quiet'])
            options = [old] + [ab for ab in options if ab != old]
        attempts = []; accepted = None
        for a,b in options:
            cut = round((a+b)/2*24000)/24000
            x = np.frombuffer(pcm[round(cut*24000)*2:round((cut+6)*24000)*2], dtype='<i2')
            stream = recognizer.create_stream()
            stream.accept_waveform(16000, resample_poly(x.astype(np.float32)/32768, 2, 3))
            recognizer.decode_stream(stream)
            actual = stream.result.text
            passed = prefix_match(row['opening'], actual)
            attempts.append(dict(quiet=[a,b],cut_s=cut,recognized=actual,prefix_match=passed))
            print(row['id'], round(cut,3), passed, actual, flush=True)
            if passed:
                accepted = attempts[-1]
                break
        output['boundaries'].append(dict(id=row['id'],opening=row['opening'],
            verified=accepted is not None, selected=accepted, attempts=attempts))
        destination.write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n')
    destination.write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n')
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path,required=True)
    parser.add_argument('--model',type=Path,default=Path.home()/'.local/share/guidebot/deps/sherpa-onnx-paraformer-zh-small-2024-03-09')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    result=verify(args.report,args.model,args.output)
    print('Verified',sum(r['verified'] for r in result['boundaries']),'/',len(result['boundaries']))

"""Operator-authored fixed narration; source audio is needed only at preparation."""
import audioop
import hashlib
import io
import os
import wave
from pathlib import Path

from GuideBot.task.guide.assets import digest, read_json, wav_info


def definition(config, point):
    path = Path(config)/'motion_plans'/(point['id']+'.json')
    if not path.exists():
        return None
    value = read_json(path)
    if value['version'] != 1 or value['text'] != point['script']:
        raise ValueError('Manual narration text changed: '+point['id'])
    if ''.join(s['prepared']['text'] for s in value['segments']) != point['script']:
        raise ValueError('Manual narration segments do not cover text')
    from GuideBot.actions.catalog import Catalog
    from GuideBot.task.guide.gestures import validate_segment
    catalog = Catalog()
    for name, expected in value['motion_snapshot'].items():
        meta = catalog.assets[name]['metadata']
        if any(meta[k] != expected[k] for k in ('version', 'sha256')):
            raise ValueError('Manual narration motion changed; rebuild: '+name)
    if 'speech_settings' in value:
        expected = {k:v for k,v in read_json(Path(config)/'speech.json').items()
                    if k != 'max_segment_chars'}
        if value['speech_settings'] != expected:
            raise ValueError('Manual narration speech changed; regenerate: '+point['id'])
    if value.get('timing_contract',{}).get('version')==4:
        from GuideBot.actions.core_timing import transition_policy
        if any(value['timing_contract'].get(k)!=v for k,v in transition_policy().items()):raise ValueError('Transition policy changed; rebuild manual narration')
    result=[];offset=0
    for row in value['segments']:
        duration = row['end_s']-row['start_s']+row['prefix_s']+row['suffix_s']
        if row['start_s'] < 0 or row['end_s'] <= row['start_s'] or min(row['prefix_s'],row['suffix_s']) < 0:
            raise ValueError('Invalid manual audio window')
        validate_segment(row['prepared'],catalog,duration)
        text=row['prepared']['text']
        result.append(dict(text=text,start=offset,end=offset+len(text),
                           key=digest(dict(source=value,segment=row)),
                           manual=dict(source_audio=value['source_audio'],source_sha256=value['source_sha256'],
                                       **row)))
        offset+=len(text)
    return result


def source_audio_path(row):
    """Keep published plan identities; use versioned audio on another machine."""
    original = Path(row['source_audio']).expanduser()
    try:
        if original.is_file() and os.access(str(original), os.R_OK):
            return original
    except OSError:
        # Published plans retain their source-machine path. Another account
        # may not even have permission to stat it; use the versioned source.
        pass
    audio_directory = Path(__file__).resolve().parents[3]/'assets/audio'
    for candidate in sorted(audio_directory.glob('*/audio.wav')):
        if hashlib.sha256(candidate.read_bytes()).hexdigest() == row['source_sha256']:
            return candidate.resolve()
    archived = Path(__file__).resolve().parents[3]/'archive/legacy/audio'
    for candidate in sorted(archived.glob('*/audio.wav')):
        if hashlib.sha256(candidate.read_bytes()).hexdigest() == row['source_sha256']:
            return candidate.resolve()
    directory = Path(__file__).resolve().parents[3]/'assets/audio/tour'
    if not (directory/'manifest.json').is_file():
        raise FileNotFoundError('Confirmed tour source audio unavailable: '+row['source_sha256'])
    manifest = read_json(directory/'manifest.json')
    if manifest.get('schema_version') != 1:
        raise ValueError('Unsupported tour audio source manifest')
    entry = manifest['sources'].get(row['source_sha256'])
    if entry is None:
        raise FileNotFoundError('Confirmed tour source audio unavailable: '+row['source_sha256'])
    path = (directory/entry['file']).resolve()
    if path.parent != directory.resolve() or path.suffix != '.wav':
        raise ValueError('Invalid tour audio source path')
    return path


def render(segment):
    row=segment['manual'];data=source_audio_path(row).read_bytes()
    if hashlib.sha256(data).hexdigest()!=row['source_sha256']:
        raise ValueError('Manual narration source audio changed')
    with wave.open(io.BytesIO(data),'rb') as source:
        if source.getnchannels()!=1 or source.getsampwidth()!=2:
            raise ValueError('Manual source must be mono PCM16')
        rate=source.getframerate();start=round(row['start_s']*rate);end=round(row['end_s']*rate)
        if end>source.getnframes():raise ValueError('Manual audio crop exceeds source')
        source.setpos(start);pcm=source.readframes(end-start)
    if rate!=24000:pcm,_=audioop.ratecv(pcm,2,1,rate,24000,None)
    pcm=bytes(round(row['prefix_s']*24000)*2)+pcm+bytes(round(row['suffix_s']*24000)*2)
    output=io.BytesIO()
    with wave.open(output,'wb') as target:
        target.setnchannels(1);target.setsampwidth(2);target.setframerate(24000);target.writeframes(pcm)
    data=output.getvalue();wav_info(data)
    return data


def publish(bundle, catalog=None):
    from GuideBot.actions.catalog import Catalog, units_for
    from GuideBot.task.guide.gestures import signature, validate_segment
    from GuideBot.task.guide.registration import atomic_json
    catalog=catalog or Catalog();segments={}
    for point in bundle['definition']['points']:
        for s in point['segments']:
            prepared=s.get('manual',{}).get('prepared')
            if prepared is None:
                prepared=dict(text=s['text'],anchors=[dict(index=i,**u,start=0.) for i,u in enumerate(units_for(s['text']))],plans=[],excluded=[])
            validate_segment(prepared,catalog,bundle['audio'][s['key']]['duration_s'])
            segments[s['key']]=prepared
    atomic_json(bundle['path']/'gestures.json',dict(version=1,signature=signature(bundle,catalog),segments=segments))

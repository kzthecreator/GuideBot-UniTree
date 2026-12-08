"""Resolve shared voice settings without loading SDKs, models or credentials."""
import json
import math
from pathlib import Path
from GuideBot.configuration import REPO

CONFIG = REPO / 'GuideBot/conversation/config/conversation.json'


def configuration():
    value = json.loads(CONFIG.read_text())
    if value.get('provider') not in {'qwen','stepfun','doubao'}:
        raise ValueError('Invalid conversation provider')
    if value.get('endpointing',{}).get('mode') not in {'cloud_auto','local_vad'}:
        raise ValueError('Invalid endpoint mode')
    if value.get('listen_denoise') not in {False,'dpdfnet'} or type(value.get('listen_agc')) is not bool:
        raise ValueError('Invalid listening DSP configuration')
    vad = value.get('vad', {})
    if not isinstance(vad, dict) or set(vad) - {'silence_s','max_speech_s','threshold','min_speech_s'}:
        raise ValueError('Invalid local VAD configuration fields')
    if any(type(v) not in (int,float) or not math.isfinite(v) or v <= 0 for v in vad.values()):
        raise ValueError('Local VAD parameters must be finite positive numbers')
    if (vad.get('threshold', .5) >= 1 or vad.get('silence_s', 1) > 10
            or vad.get('min_speech_s', .25) > vad.get('max_speech_s', 30)):
        raise ValueError('Local VAD threshold or duration is out of range')
    return value


def apply_audio(prepared):
    value = configuration()
    prepared['audio'].update(listen_denoise=value['listen_denoise']=='dpdfnet',listen_agc=value['listen_agc'])
    prepared['endpoint_options'] = value.get('vad', {})
    return prepared

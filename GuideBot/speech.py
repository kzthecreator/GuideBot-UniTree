"""StepFun conversation/TTS policy, independent of the active tour provider."""
import json
from GuideBot.configuration import USER_CONFIG_DIRECTORY


def settings():
    value = json.loads((USER_CONFIG_DIRECTORY/'conversation/providers/stepfun/config/speech.json').read_text(encoding='utf-8'))
    if not value.get('voice') or value.get('speed') != 1.0:
        raise ValueError('Shared speech requires a voice and normal speed 1.0')
    return value


def voice(requested=None):
    selected = settings()['voice']
    if requested and requested != selected:
        raise ValueError('Voice override conflicts with GuideBot/conversation/providers/stepfun/config/speech.json')
    return selected


def speed(requested=None):
    selected = settings()['speed']
    if requested is not None and requested != selected:
        raise ValueError('Speed override conflicts with GuideBot/conversation/providers/stepfun/config/speech.json')
    return selected

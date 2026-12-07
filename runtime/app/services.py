"""Choose a business service without changing ROS resource mode or authorization."""
from pathlib import Path
import os

from GuideBot.configuration import read_prompt


def voice_provider(options):
    return options.get('voice_provider') or 'qwen'


def validate_options(options):
    service = options.get('service') or 'conversation'
    if service not in {'conversation','tour'}:
        raise ValueError('Unknown business service')
    if options.get('tour_resume_planner'):
        if service != 'tour' or voice_provider(options) != 'qwen':
            raise ValueError('--tour-resume-planner requires tour and qwen')
        if options.get('gestures') or options.get('gesture_backend'):
            raise ValueError('Resume planner experiment is speech-only; omit gestures')
    if options.get('tour_config') and service != 'tour':
        raise ValueError('--tour-config requires the tour service')
    if voice_provider(options) == 'qwen' and options.get('voice'):
        raise ValueError('Qwen音色通过 developer/config/qwen/realtime.json 配置')
    if voice_provider(options) == 'doubao':
        if options.get('sync_knowledge_before_start') or options.get('voice'):
            raise ValueError('豆包使用本地园区资料，音色通过 SEEDUPLEX_VOICE 配置。')
    if service == 'tour' and options.get('sync_knowledge_before_start'):
        raise ValueError('Tour does not use conversation knowledge sync')
    return service


def prepare(options):
    options = dict(options, voice_provider=voice_provider(options))
    if validate_options(options) == 'conversation':
        from GuideBot.conversation.session import prepare as prepare_conversation
        return prepare_conversation(options)
    from GuideBot.conversation.knowledge import load_secret
    from GuideBot.tour.assets import CONFIG, load_bundle
    from GuideBot.tour.context import render
    from GuideBot.tour.controller import TourController
    if options.get('tour_resume_planner'):
        from GuideBot.tour.assets import plan
        from GuideBot.tour.qwen_resume_experiment import experiment_bundle
        bundle = experiment_bundle(dict(definition=plan(options.get('tour_config') or CONFIG)))
    else:
        bundle = load_bundle(options.get('tour_config') or CONFIG)
    speech = bundle['definition']['speech']
    duplex = speech['model'] == 'seeduplex-1.2.6.1'
    if options.get('gestures') or options.get('gesture_backend'):
        from GuideBot.tour.gestures import load_gestures
        if load_gestures(bundle) is None:
            raise ValueError('Selected tour has no prepared gestures')
    prompt = read_prompt('tour/prompt.md')
    template = read_prompt('tour/context_template.md')
    render(template, TourController(bundle['definition']['points'], bundle['definition']['bundle_id']))
    if voice_provider(options) == 'doubao':
        from GuideBot.conversation.doubao import settings
        doubao = settings()
        if duplex:
            doubao = dict(doubao, voice=speech['voice'], speed=speech['speed'])
        secret = doubao['secret']
    elif voice_provider(options) == 'qwen':
        from GuideBot.conversation.qwen_m260c import settings
        qwen = settings(options)
        doubao, secret = None, qwen['secret']
    else:
        from GuideBot.conversation.stepfun_m260c import settings
        stepfun = settings(options)
        doubao, secret = None, stepfun['secret']
    return dict(secret=secret, bundle=bundle, prompt=prompt, context_template=template, doubao=doubao,
                stepfun=stepfun if voice_provider(options)=='stepfun' else None,
                qwen=qwen if voice_provider(options)=='qwen' else None)


def build_session(options, directory, prepared, gesture_service_factory):
    options = dict(options, voice_provider=voice_provider(options))
    if validate_options(options) == 'conversation':
        from GuideBot.conversation.session import build_session as build_conversation
        return build_conversation(options, directory, prepared, gesture_service_factory)
    from GuideBot.conversation.session import STANDARD_AEC_MODEL
    from GuideBot.tour.stepfun import StepFunTourSession
    session_type, extra = StepFunTourSession, {'stepfun': prepared.get('stepfun') or {}}
    if voice_provider(options) == 'doubao':
        from GuideBot.tour.doubao import DoubaoTourSession
        session_type, extra = DoubaoTourSession, {'doubao': prepared['doubao']}
    elif voice_provider(options) == 'qwen':
        from GuideBot.tour.qwen import QwenTourSession
        session_type, extra = QwenTourSession, {'qwen': prepared['qwen']}
        if options.get('tour_resume_planner'):
            from GuideBot.tour.qwen_resume_experiment import QwenResumeExperiment
            session_type = QwenResumeExperiment
    extra['force_submit'] = options.get('force_submit', False)
    return session_type(prepared['secret'], Path(directory), prepared['bundle'], prepared['prompt'],
        prepared['context_template'], start_point=options.get('start_point', 0), voice=(prepared.get('stepfun') or {}).get('voice',options.get('voice')),
        chunk_ms=200, gain=float(os.environ.get('G1_SPEAKER_GAIN','1.5')),
        diagnose_audio=options.get('diagnose_audio', True), vad_energy=options.get('vad_energy',4999),
        aec=True, aec_model=STANDARD_AEC_MODEL, mic_gate_dbfs=None, agc=True,
        timestamps=options.get('timestamps', False),
        gestures=options.get('gestures', False) or options.get('gesture_backend') is not None,
        gesture_backend=options.get('gesture_backend') or 'simulated',
        gesture_service_factory=gesture_service_factory, **extra)

"""Choose a business service without changing ROS resource mode or authorization."""
from pathlib import Path
import os

from GuideBot.configuration import read_prompt


def voice_provider(options):
    return options.get('voice_provider') or ('doubao' if options.get('service') == 'tour' else 'stepfun')


def validate_options(options):
    service = options.get('service') or 'conversation'
    if service not in {'conversation','tour'}:
        raise ValueError('Unknown business service')
    if options.get('tour_config') and service != 'tour':
        raise ValueError('--tour-config requires the tour service')
    if voice_provider(options) == 'doubao':
        if options.get('sync_knowledge_before_start') or options.get('voice'):
            raise ValueError('豆包使用本地园区资料，音色通过 SEEDUPLEX_VOICE 配置。')
    if options.get('tour_navigation'):
        if service != 'tour': raise ValueError('--tour-navigation requires tour')
        if not (options.get('gestures') or options.get('gesture_backend')):
            raise ValueError('完整导览需要 --gestures 或 --gesture-backend unitree')
    if service == 'tour' and options.get('sync_knowledge_before_start'):
        raise ValueError('Tour does not use conversation knowledge sync')
    return service


def prepare(options):
    if validate_options(options) == 'conversation':
        from GuideBot.conversation.session import prepare as prepare_conversation
        return prepare_conversation(options)
    from GuideBot.conversation.knowledge import load_secret
    from GuideBot.tour.assets import CONFIG, load_bundle
    from GuideBot.tour.context import render
    from GuideBot.tour.controller import TourController
    bundle = load_bundle(options.get('tour_config') or CONFIG)
    speech = bundle['definition']['speech']
    duplex = speech['model'] == 'seeduplex-1.2.6.1'
    if duplex and voice_provider(options) != 'doubao':
        raise ValueError('SeedDuplex tour audio requires --voice-provider doubao')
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
    else:
        doubao, secret = None, load_secret()
    return dict(secret=secret, bundle=bundle, prompt=prompt, context_template=template, doubao=doubao)


def build_session(options, directory, prepared, gesture_service_factory):
    if validate_options(options) == 'conversation':
        from GuideBot.conversation.session import build_session as build_conversation
        return build_conversation(options, directory, prepared, gesture_service_factory)
    from GuideBot.conversation.session import STANDARD_AEC_MODEL
    from GuideBot.tour.session import TourSession
    session_type, extra = TourSession, {}
    if voice_provider(options) == 'doubao':
        from GuideBot.tour.doubao import DoubaoTourSession
        session_type, extra = DoubaoTourSession, {'doubao': prepared['doubao']}
    navigator_factory = None
    if options.get('tour_navigation'):
        from GuideBot.tour.integrated_navigation import IntegratedNavigator, load_config
        config = load_config(options['tour_navigation'], prepared['bundle'])
        navigator_factory = lambda emit: IntegratedNavigator(config, emit, directory)
        if voice_provider(options) == 'doubao':
            extra['voice_interrupt_enabled'] = options.get('tour_voice_interrupt', 'wake') == 'wake'
    return session_type(prepared['secret'], Path(directory), prepared['bundle'], prepared['prompt'],
        prepared['context_template'], navigator_factory=navigator_factory,
        integrated=bool(options.get('tour_navigation')), start_point=options.get('start_point', 0), voice=options.get('voice'),
        chunk_ms=200, gain=float(os.environ.get('G1_SPEAKER_GAIN','1.5')),
        diagnose_audio=options.get('diagnose_audio', True), vad_energy=options.get('vad_energy',4999),
        aec=True, aec_model=STANDARD_AEC_MODEL, mic_gate_dbfs=None, agc=True,
        timestamps=options.get('timestamps', False),
        gestures=options.get('gestures', False) or options.get('gesture_backend') is not None,
        gesture_backend=options.get('gesture_backend') or 'simulated',
        gesture_service_factory=gesture_service_factory, **extra)

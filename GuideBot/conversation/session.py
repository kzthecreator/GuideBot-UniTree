"""Construct the fixed acoustic frontend; lifecycle belongs to ROS, not this module."""
import os
from pathlib import Path

from GuideBot.conversation.knowledge import USER_CONFIG_DIRECTORY, load_secret, load_knowledge, read_conversation_prompt, sync_knowledge
from GuideBot.conversation.core import RealtimeSession

STANDARD_AEC_MODEL = Path(os.environ.get('LOCALVQE_MODEL', Path.home()/'.local/share/guidebot/deps/LocalVQE/models/localvqe-v1.2-1.3M-f32.gguf'))


def prepare(options):
    gestures = options.get('gestures', False) or options.get('gesture_backend') is not None
    if gestures and not options.get('no_motion'):
        from GuideBot.actions.provider import validate_configuration
        validate_configuration()
    if options.get("voice_provider") == "doubao":
        from GuideBot.conversation.providers.doubao.session import settings
        from GuideBot.conversation.configuration import apply_audio
        return apply_audio(settings(options))
    if options.get('voice_provider') == 'stepfun':
        from GuideBot.conversation.providers.stepfun.session import settings
        from GuideBot.conversation.configuration import apply_audio
        return apply_audio(settings(options))
    if options.get('voice_provider') == 'qwen':
        from GuideBot.conversation.providers.qwen.session import settings
        from GuideBot.conversation.configuration import apply_audio
        return apply_audio(settings(options))
    secret = load_secret()
    directory = Path(USER_CONFIG_DIRECTORY)
    knowledge_directory = directory/'conversation'/'knowledge'
    if options.get('sync_knowledge_before_start'):
        knowledge = sync_knowledge(knowledge_directory, secret=secret).vector_store_id
    else:
        knowledge = load_knowledge(knowledge_directory)
    return dict(secret=secret, instructions=read_conversation_prompt(directory), vector_store_id=knowledge)


def build_session(options, directory, prepared, gesture_service_factory):
    session_type, extra = RealtimeSession, {}
    if options.get('voice_provider') == 'doubao':
        from GuideBot.conversation.providers.doubao.session import DoubaoSession
        session_type, extra = DoubaoSession, {'doubao': prepared}
    elif options.get('voice_provider') == 'stepfun':
        from GuideBot.conversation.providers.stepfun.session import StepFunM260CSession
        session_type, extra = StepFunM260CSession, {'stepfun': prepared}
    elif options.get('voice_provider') == 'qwen':
        from GuideBot.conversation.providers.qwen.session import QwenM260CSession
        session_type, extra = QwenM260CSession, {'qwen': prepared}
    if extra:
        extra['force_submit'] = options.get('force_submit', False)
    return session_type(prepared['secret'], directory,
        options.get('voice'),
        int(os.environ.get('G1_PLAY_CHUNK_MS', '1000')), float(os.environ.get('G1_SPEAKER_GAIN', '1.5')),
        vector_store_id=prepared['vector_store_id'], instructions=prepared['instructions'],
        diagnose_audio=options.get('diagnose_audio') is not False, vad_energy=options.get('vad_energy', 4999),
        aec=True, aec_model=STANDARD_AEC_MODEL, aec_delay_ms=0, mic_gate_dbfs=None, agc=True,
        timestamps=options.get('timestamps', False),
        gestures=options.get('gestures', False) or options.get('gesture_backend') is not None,
        gesture_backend=options.get('gesture_backend') or 'simulated', gesture_service_factory=gesture_service_factory, **extra)

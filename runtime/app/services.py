"""Select supported business services; legacy tour entry is archived."""


def voice_provider(options):
    if options.get('voice_provider'):
        return options['voice_provider']
    from GuideBot.conversation.configuration import configuration
    return configuration()['provider']


def validate_options(options):
    service = options.get('service') or 'conversation'
    if service not in {'conversation', 'competition'}:
        raise ValueError('旧 tour 入口已归档；请使用 main.py --task 2，或 tools/test_tour_wake.py')
    if options.get('tour_resume_planner') or options.get('tour_config'):
        raise ValueError('旧导览配置和续讲实验已归档；请使用正式任务或 tools/test_tour_wake.py')
    if voice_provider(options) == 'qwen' and options.get('voice'):
        raise ValueError('Qwen音色通过 GuideBot/conversation/providers/qwen/config/realtime.json 配置')
    if voice_provider(options) == 'doubao':
        if options.get('sync_knowledge_before_start') or options.get('voice'):
            raise ValueError('豆包使用本地园区资料，音色通过 SEEDUPLEX_VOICE 配置。')
    return service


def prepare(options):
    options = dict(options, voice_provider=voice_provider(options))
    if validate_options(options) == 'competition':
        from GuideBot.task.runtime import preflight
        return preflight(options)
    from GuideBot.conversation.session import prepare as prepare_conversation
    return prepare_conversation(options)


def build_session(options, directory, prepared, gesture_service_factory):
    options = dict(options, voice_provider=voice_provider(options))
    if validate_options(options) == 'competition':
        from GuideBot.task.runtime import CompetitionSession
        return CompetitionSession(options, directory, prepared, gesture_service_factory)
    from GuideBot.conversation.session import build_session as build_conversation
    return build_conversation(options, directory, prepared, gesture_service_factory)

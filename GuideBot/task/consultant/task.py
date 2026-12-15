"""Competition task 1 welcomes visitors and hosts the sandbox consultation."""
from GuideBot.task.context import TaskOutcome


def run(context):
    context.conversation.wait_wake('consultant')
    context.conversation.play(context.assets.get('guide_point0_welcome'))
    narration = context.assets.get('guide_point1_narration')
    owner = getattr(context.conversation, 'owner', None)
    if getattr(owner, 'options', {}).get('fast'):
        from GuideBot.task.guide.fast import clip_consultation
        narration = clip_consultation(narration, owner.directory / 'fast' / narration['id'])
    if getattr(owner, 'shared_transport', None) is not None:
        context.navigation.navigate('point1', load_arrival=lambda: context.conversation.preload_recording(narration))
    else:
        context.navigation.navigate('point1')
    context.conversation.narrate_then_consult(narration)
    return TaskOutcome(next_task=2)

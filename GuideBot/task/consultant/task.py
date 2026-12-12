"""Competition task 1: greeting, sandbox consultation and listening-only transition."""
from contextlib import nullcontext

from GuideBot.task.context import TaskOutcome


def run(context):
    context.conversation.wait_wake('consultant')
    prepare = getattr(type(context.conversation), 'prepare_consultation', None)
    with prepare(context.conversation) if prepare is not None else nullcontext():
        context.conversation.play(context.assets.get('consultant_point0_welcome'))
        if getattr(getattr(context.conversation, 'owner', None), 'shared_transport', None) is not None:
            arrival = context.assets.get('consultant_point1_arrival')
            context.navigation.navigate('point1', load_arrival=lambda: context.conversation.preload_recording(arrival))
        else:
            context.navigation.navigate('point1')
        context.conversation.questions_until_wake('consultant')
    return TaskOutcome(next_task=2)

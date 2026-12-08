"""Competition task 1: greeting, sandbox consultation and listening-only transition."""
from GuideBot.task.context import TaskOutcome


def run(context):
    if not context.standalone:
        context.navigation.navigate('point0')
    context.conversation.wait_wake('consultant')
    context.conversation.play(context.assets.get('consultant_point0_welcome'))
    context.navigation.navigate('point1')
    context.conversation.questions_until_wake('consultant')
    return TaskOutcome(next_task=2)

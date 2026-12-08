"""Competition task 3 stops at the separate elevator waypoint; no button control."""
from GuideBot.task.context import TaskOutcome


def run(context):
    context.conversation.play(context.assets.get('elevator_point2_departure'))
    context.navigation.navigate('elevator')
    return TaskOutcome()

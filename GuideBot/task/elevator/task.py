"""Navigate to the elevator waypoint before the host hands off to ELEPRESS2."""
from GuideBot.task.context import TaskOutcome


def run(context):
    context.conversation.play(context.assets.get('elevator_point3_departure'))
    context.navigation.navigate('point3')
    return TaskOutcome()

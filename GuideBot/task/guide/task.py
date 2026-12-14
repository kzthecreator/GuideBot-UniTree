"""Competition task 2 leads visitors to the company wall."""
from GuideBot.task.context import TaskOutcome


def run(context):
    context.conversation.play(context.assets.get('guide_point2_departure'))
    context.conversation.guide(context.assets.get('guide_point2_company_wall'), context.navigation)
    return TaskOutcome(next_task=3)

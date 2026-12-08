"""Competition task 2: interruptible prepared narration at two stations."""
from GuideBot.task.context import TaskOutcome


def run(context):
    context.conversation.guide(
        context.assets.get('guide_point1_sandbox'),
        context.assets.get('guide_point2_company_wall'), context.navigation)
    return TaskOutcome(next_task=3)

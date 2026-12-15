"""Only this module decides whether the next competition task runs."""
from importlib import import_module

TASKS = {1: 'consultant', 2: 'guide', 3: 'elevator'}


class TaskRunner:
    def __init__(self, context, task=None, *, last_task=3):
        if task is not None and task not in TASKS:
            raise ValueError('Task must be 1, 2 or 3')
        self.context, self.task = context, task
        self.last_task = last_task

    def run(self):
        current = self.task or 1
        self.context.standalone = self.task is not None
        while current is not None:
            if self.context.stopping is not None and self.context.stopping.is_set():
                raise InterruptedError('Competition stopped')
            self.context.emit('task.started', task=current, name=TASKS[current])
            outcome = import_module('GuideBot.task.' + TASKS[current] + '.task').run(self.context)
            self.context.emit('task.finished', task=current, next_task=outcome.next_task)
            if self.task is not None:
                if outcome.next_task is not None:
                    self.context.emit('task.standalone_exit', next_task=outcome.next_task,
                                      message='即将进入任务{}；单任务模式退出。'.format(outcome.next_task))
                return outcome
            if current == self.last_task:
                return outcome
            current = outcome.next_task
        return outcome

"""Task-facing services. Task code owns sequence, not SDK or cloud setup."""
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class TaskOutcome:
    next_task: Optional[int] = None


@dataclass
class TaskContext:
    navigation: object
    conversation: object
    assets: object
    events: object
    standalone: bool = False
    stopping: object = None

    def emit(self, kind, **fields):
        self.events(kind, **fields)

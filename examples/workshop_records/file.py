"""A local notebook. The reader returns at most twenty entries."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Literal

import hug

Minutes = Annotated[int, hug.Duration("minutes")]


@hug.requires_positive("minutes", field="remind", message="Choose a duration first.")
@dataclass
class Task:
    title: Annotated[str, hug.NonEmpty()]
    station: Literal["Bench", "Lathe"]
    minutes: Minutes = 0
    remind: bool = False
    notes: Annotated[str, hug.TextArea(rows=3)] = ""
    created: datetime = field(init=False, default_factory=lambda: datetime.now(UTC))


_tasks = hug.store.sqlite("workshop.sqlite3").collection("tasks", Task)


def record(task: Task):
    """Save a task. Reminder records a preference only."""
    return f"Saved task {_tasks.add(task)}."


def recent() -> list[Task]:
    """The latest twenty tasks."""
    return list(_tasks.recent().items)


hug.refresh(recent, after=record)

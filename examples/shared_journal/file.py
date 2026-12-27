"""Fictional workshop activities. Launch from a disposable directory."""

from dataclasses import dataclass
from datetime import UTC, datetime

import hug


@dataclass
class Activity:
    title: str
    occurred: datetime


activities = hug.store.sqlite("journal.sqlite3").collection("activities", Activity)


def record(title: str):
    """Record the time the activity occurred."""
    return activities.add(Activity(title, datetime.now(UTC)))


def correct(entry: int, revision: int, title: str):
    """Change the title only on the revision you read."""
    activities.update(entry, revision, title=title)
    return "Correction accepted locally."


def recent() -> list[Activity]:
    """Read the newest ten activities."""
    return [row.record for row in activities.snapshots(limit=10).items]

"""Fictional workshop activities. Names are reserved even after archiving."""

from dataclasses import dataclass
from typing import Annotated

import hug

ActivityName = Annotated[str, hug.Unique(case_sensitive=False)]


@dataclass
class Activity:
    name: ActivityName
    archived: bool = False


activities = hug.store.sqlite("unique.sqlite3").collection("activities", Activity)


def create_activity(name: ActivityName):
    return activities.add(Activity(name))


def rename(entry: int, revision: int, name: ActivityName):
    activities.update(entry, revision, name=name)
    return "Renamed"


@dataclass
class ActivityRow:
    name: str
    entry: int
    revision: int


def recent() -> list[ActivityRow]:
    return [
        ActivityRow(item.record.name, item.id, item.revision)
        for item in activities.snapshots().items
    ]


hug.refresh(recent, after=(create_activity, rename))

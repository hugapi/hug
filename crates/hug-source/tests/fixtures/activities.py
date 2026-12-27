"""Fictional rehearsal data. Copy this file into a new disposable directory."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Activity:
    title: str
    author: str
    timestamp: datetime = field(default_factory=datetime.now, init=False)
    _internal: str = field(default="private-example", init=False)


_activities: list[Activity] = []


def create_activity(activity: Activity):
    _activities.append(activity)


def activities() -> list[Activity]:
    return _activities


def export_activity(title: str) -> str:
    return title.upper()

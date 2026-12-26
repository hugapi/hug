from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import hug

Positive = Annotated[int, hug.Range(ge=1)]


@dataclass
class Entry:
    task: str
    quantity: int
    note: str
    occurred: datetime
    recorded: datetime


entries = hug.store.sqlite("workshop.sqlite3").collection("entries", Entry)


def record(
    task: Literal["Cut", "Sand", "Paint"],
    quantity: Positive = 1,
    note: str = "",
    minutes_ago: Annotated[int, hug.Range(ge=0, le=1440)] = 0,
):
    """Leave minutes ago at zero for now, or enter up to 24 hours."""
    now = datetime.now(UTC)
    occurred = now - timedelta(minutes=minutes_ago)
    number = entries.add(Entry(task, quantity, note, occurred, now))
    return f"Saved entry {number}."

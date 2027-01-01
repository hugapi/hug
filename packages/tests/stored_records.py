"""Records that hug.store kept before hug-storage was a package of its own.

`python stored_records.py` writes stored_records.sql again. Do that only for a
change of the format that is meant, because old files must still open.
"""

import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from enum import Enum
from pathlib import Path
from typing import Annotated, Literal

import hug
import hug.store

STORED = Path(__file__).with_name("stored_records.sql")


class Kind(Enum):
    HOT = "hot"
    COLD = "cold"


@dataclass
class Project:
    title: Annotated[str, hug.Unique()]
    owner: str
    archived: bool = False


@dataclass
class Line:
    sku: str
    count: int


def collections(store):
    """The collections of this file, with every feature that changes a schema."""
    projects = store.collection("projects", Project)

    @hug.required_if("urgent", field="reason", message="Say why it is urgent.")
    @dataclass
    class Order:
        name: Annotated[str, hug.Length(max=20)]
        weight: Annotated[float, hug.Range(gt=0)]
        minutes: Annotated[int, hug.Duration("minutes")] = 5
        day: date = date(2027, 1, 2)
        at: time = time(9, 30)
        made: datetime = datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)
        kind: Kind = Kind.HOT
        size: Literal["s", "l"] = "s"
        urgent: bool = False
        reason: str | None = None
        project: Annotated[int | None, hug.Reference(projects, label="title")] = None
        tags: list[str] = field(default_factory=list)
        lines: list[Line] = field(default_factory=list)

    return projects, store.collection("orders", Order), Order


def fill(store):
    projects, orders, order = collections(store)
    first = projects.add(Project("Garden \u00e9", "ada"))
    orders.add(order("tea", 2.5, project=first, tags=["a"], lines=[Line("x", 2)]))
    identifier = orders.add(order("ice", 1.0, kind=Kind.COLD, size="l"))
    orders.update(identifier, 1, urgent=True, reason="It melts.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "old.sqlite3")
        fill(hug.store.sqlite(path))
        with closing(sqlite3.connect(path)) as connection:
            STORED.write_text("\n".join(connection.iterdump()) + "\n", "utf-8")

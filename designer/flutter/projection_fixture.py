"""Fictional stock for matching Linux and browser projection rehearsals."""

MODULE = "inventory.py"
SOURCE = b"""from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

@dataclass
class Part:
    label: str
    units: int
    day: date
    shelf: str
    _internal: str = field(default='private-example', init=False)


_parts: list[Part] = [
    Part('Hinge', 72, date(2031,5,2), 'Cabinet'),
    Part('Bolt', 54, date(2031,5,3), 'Locker'),
]


def store(part: Part):
    Path('written').touch()
    _parts.append(part)


def stock() -> list[Part]:
    return _parts
"""

RULES = {
    "calendar": 'title="label"\ntime="day"',
    "chart": 'title="label"\nmetric="units"',
    "selection": 'title="label"',
    "custom": 'title="label"\nbadge="units"\nformat="uppercase"\ncompanion="table"',
    "json": "",
    "grid": 'title="label"',
    "cards": 'title="label"',
    "list": 'title="label"',
    "timeline": 'title="label"\ntime="day"',
    "table": "",
    "auto": "",
    "summary": 'metric="units"',
}

LABEL = "Search this page · Stock"


def settings(kind):
    rule = RULES[kind]
    return f"""[modules."inventory.py"]
layout="stack"
[visual."inventory.py"]
version=1
[visual."inventory.py".results."inventory.py:stock".shared]
kind="{kind}"
fields=["label","units","day"]
search=true
{rule}
"""


# Reuse the gallery schema with private and deliberately unprojected text.
# The reader is explicitly trusted only during the independent app launch.
MODEL, _, _ = SOURCE.partition(b"_parts: list[Part]")
PAGED = (
    MODEL
    + b"""
from typing import Literal
import hug


def _mark(event):
    with open("calls", "a") as f:
        print(event, file=f)


_mark("imported")
_parts = [
    Part("Hinge", 72, date(2031,5,2), "Cabinet"),
    Part("Bolt", 54, date(2031,5,3), "Locker"),
    Part("Latch", 31, date(2031,5,4), "Pantry"),
    Part("Screw", 16, date(2031,5,5), "Drawer"),
]


def store(title: str):
    _mark("write")
    raise AssertionError("No submission expected")


def stock(cursor=None, limit=2, *, station: Literal["All", "Bench"]="All") -> hug.Page[Part]:
    _mark(f"{station} {limit} {cursor or 'first'}")
    rows = _parts if station == "All" else _parts[:1] + _parts[2:]
    start = 0 if cursor is None else int(cursor)
    end = start + limit
    return hug.Page(rows[start:end], str(end) if end < len(rows) else None)


hug.refresh(stock, after=store)
"""
)

NAMES = ("Hinge", "Bolt", "Latch", "Screw")
HIDDEN = ("Cabinet", "Locker", "Pantry", "Drawer", "private-example", "_internal")
CALLS = [
    "imported",
    "All 2 first",
    "All 2 2",
    "All 2 first",
    "Bench 2 first",
    "Bench 2 2",
    "Bench 2 first",
]


# Match the review warning for an explicit, non-paged reader. Drive the
# failure through a successful write and recover only through a read.
BOUNDED = (
    MODEL
    + b"""
import hug


def _mark(event):
    with Path("calls").open("a") as log:
        print(event, file=log)


def add_one():
    _mark("write")
    Path("overflow").touch()
    return "Saved once"


def stock() -> list[Part]:
    count = 101 if Path("overflow").exists() else 100
    _mark(f"read {count}")
    return [Part("Hinge", 1, date(2031,5,2), "Cabinet") for _ in range(count)]


hug.refresh(stock, after=add_one)
"""
)
FULL = "100 records on this page Units total · 100"
ERROR = "Could not read entries. Try refreshing."
TRACE = ["read 100", "write", "read 101", "read 100"]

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

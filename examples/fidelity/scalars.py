"""Independent answers make type changes visible even when values compare equal."""

from datetime import date
from enum import Enum, StrEnum
from typing import Literal

import hug


class Color(Enum):
    BLUE = "blue"


class Speed(StrEnum):
    FAST = "fast"


@hug.example(
    color=Color.BLUE,
    day=date.fromisoformat("2024-02-29"),
    count=9223372036854775807,
    ready=True,
    unit="kg",
    amount=0.1,
    note="",
).returns("blue 2024-02-29 9223372036854775807 True kg 0.30000000000000004 ''")
@hug.example(
    color=Color.BLUE,
    day=date.fromisoformat("2000-01-01"),
    count=-9223372036854775808,
    ready=False,
    unit="lb",
    amount=0.0,
    note=None,
).returns("blue 2000-01-01 -9223372036854775808 False lb 0.2 None")
def describe(
    color: Color,
    day: date,
    count: int,
    ready: bool,
    unit: Literal["kg", "lb"],
    amount: float,
    note: str | None = "default",
) -> str:
    if (
        color is not Color.BLUE
        or type(day) is not date
        or type(count) is not int
        or type(ready) is not bool
        or type(amount) is not float
        or type(unit) is not str
    ):
        raise TypeError
    return f"{color.value} {day} {count} {ready} {unit} {amount + 0.2} {note!r}"


@hug.example(speed="fast").returns(True)
def equal(speed: Speed) -> bool:
    return speed == Speed.FAST


@hug.example(speed=Speed.FAST).returns(True)
def identical(speed: Speed) -> bool:
    return speed is Speed.FAST


@hug.example(color=Color.BLUE).returns(Color.BLUE)
def echo(color: Color) -> Color:
    return color

"""Examples and rules that belong to a function, not to one interface."""

from datetime import date
from typing import Annotated

import hug

CALLS = []


@hug.require(lambda count: count != 13, field="count", message="Thirteen is reserved.")
@hug.ensure(lambda result: result < 1000)
@hug.example(count=2).returns(4)
def double(count: int) -> int:
    """Double a count within the agreed limits."""
    CALLS.append("double")
    return count * 2


@hug.example(count=2).returns(4)
def sampled(count: int) -> int:
    """Carry an example and no rules."""
    CALLS.append("sampled")
    return count * 2


def bounded(*, count: Annotated[int, hug.Range(ge=1, le=10)]) -> int:
    """Accept a count from one to ten."""
    CALLS.append("bounded")
    return count


def floor(*, count: Annotated[int, hug.Range(ge=1)]) -> str:
    """Accept any positive count."""
    CALLS.append("floor")
    return str(count)


def label(*, text: Annotated[str, hug.Length(min=2, max=5)]) -> str:
    """Accept short text."""
    CALLS.append("label")
    return text


def contact(*, email: Annotated[str, hug.Email()]) -> str:
    """Accept an address."""
    CALLS.append("contact")
    return email


def note(*, text: Annotated[str, hug.NonEmpty()]) -> str:
    """Accept text with something in it."""
    CALLS.append("note")
    return text


@hug.not_before("start", field="end", message="End on or after the start.")
def span(*, start: date, end: date) -> int:
    """Count the days between two dates."""
    CALLS.append("span")
    return (end - start).days


@hug.required_if("gift", field="message", message="Write a gift message.")
def wrap(*, gift: bool = False, message: str = "") -> str:
    """Ask for a message only with a gift."""
    CALLS.append("wrap")
    return f"{gift} {message}"


@hug.requires_positive("minutes", field="alarm", message="Set a duration first.")
def timer(*, minutes: int = 0, alarm: bool = False) -> str:
    """Only sound an alarm after some time."""
    CALLS.append("timer")
    return f"{minutes} {alarm}"

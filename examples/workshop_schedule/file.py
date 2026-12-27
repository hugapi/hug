"""Schedule inspections in Los Angeles time. This app sends no alerts."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import hug

_shop = ZoneInfo("America/Los_Angeles")


@dataclass
class Inspection:
    equipment: str
    due: datetime


_checks = hug.store.sqlite("schedule.sqlite3").collection("checks", Inspection)


def schedule(
    equipment: Annotated[str, hug.NonEmpty()],
    due: datetime,
    occurrence: Literal["earlier", "later"] | None = None,
):
    """Choose an occurrence only when the clock repeats an hour."""
    try:
        instant = hug.schedule.instant(due, zone=_shop, occurrence=occurrence)
    except ValueError as error:
        raise hug.InputError("due", str(error)) from None
    return f"Scheduled check {_checks.add(Inspection(equipment, instant))}."


def _agenda(**filters):
    page = _checks.recent(order_by="due", oldest_first=True, **filters)
    return [
        Inspection(item.equipment, item.due.astimezone(_shop)) for item in page.items
    ]


def agenda() -> list[Inspection]:
    """First twenty checks in time order, including overdue checks."""
    return _agenda()


@hug.not_before("first", field="last", message="Choose the same day or later.")
def during(first: date, last: date) -> list[Inspection]:
    """First twenty checks on the selected days, including both dates."""
    return _agenda(between={"due": hug.schedule.date_range(first, last, zone=_shop)})


hug.refresh(agenda, after=schedule)

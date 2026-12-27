"""Translate local calendar choices and elapsed intervals to UTC instants.

All calculations are explicit. Nothing runs in the background.
"""

from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Literal

__all__ = ["date_range", "instant", "next_due"]


def instant(
    local: datetime,
    *,
    zone: tzinfo,
    occurrence: Literal["earlier", "later"] | None = None,
) -> datetime:
    """Resolve a local form value. Reject gaps and require a choice for repeated times.

    Use a zoneinfo.ZoneInfo or datetime.timezone, never the host's implicit zone.
    Returns an aware UTC datetime.
    """
    if type(local) is not datetime or local.tzinfo is not None or local.fold:
        raise ValueError("Use a local datetime without an offset or fold.")
    if not isinstance(zone, tzinfo):
        raise TypeError("Choose an explicit time zone.")
    if occurrence not in (None, "earlier", "later"):
        raise ValueError("Choose earlier or later for a repeated time.")
    # Attaching zoneinfo alone silently accepts a nonexistent wall time.
    # Round-trip both possibilities, comparing instants in UTC to retain fold.
    candidates = set()
    for fold in (0, 1):
        candidate = local.replace(tzinfo=zone, fold=fold)
        if candidate.utcoffset() is None:
            raise ValueError("Choose a zone with a known offset.")
        try:
            utc = candidate.astimezone(UTC)
            if utc.astimezone(zone).replace(tzinfo=None) == local:
                candidates.add(utc)
        except OverflowError:
            raise ValueError("Choose a date within the UTC calendar.") from None
    if not candidates:
        raise ValueError(
            "This time does not exist in the selected zone. Choose another time."
        )
    if len(candidates) > 1 and occurrence is None:
        raise ValueError("This time occurs twice. Choose earlier or later.")
    return max(candidates) if occurrence == "later" else min(candidates)


def date_range(first: date, last: date, *, zone: tzinfo) -> tuple[datetime, datetime]:
    """Include both selected local dates using a half-open UTC interval for between.

    Fail explicitly if either boundary midnight is skipped or repeated.
    """
    if type(first) is not date or type(last) is not date or last < first:
        raise ValueError("Choose dates with the last on or after the first.")
    if last == date.max:
        raise ValueError("Leave room for the midnight after the last date.")
    return (
        instant(datetime.combine(first, time.min), zone=zone),
        instant(datetime.combine(last + timedelta(days=1), time.min), zone=zone),
    )


def next_due(start: datetime, *, every: timedelta, after: datetime) -> datetime:
    """First instant in start + n * every strictly after the supplied instant.

    Intervals use elapsed time, even across clock changes. No polling or delivery.
    """
    if type(every) is not timedelta or every <= timedelta(0):
        raise ValueError("Choose a positive interval.")
    if any(type(t) is not datetime or t.utcoffset() is None for t in (start, after)):
        raise ValueError("Use aware datetimes for start and after.")
    try:
        start = start.astimezone(UTC)
        after = after.astimezone(UTC)
        if after < start:
            return start
        return start + ((after - start) // every + 1) * every
    except OverflowError:
        raise ValueError("The next occurrence is outside the UTC calendar.") from None

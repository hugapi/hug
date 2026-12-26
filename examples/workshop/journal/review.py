from datetime import UTC, date, datetime, time, timedelta

from file import entries

import hug


def review(day: date, task: str = "") -> str:
    """Total activities by local occurrence date. Leave task blank or match it exactly."""
    try:
        midnight = datetime.combine(day, time.min)
        start = midnight.astimezone(UTC)
        stop = (midnight + timedelta(days=1)).astimezone(UTC)
    except (OverflowError, OSError, ValueError):
        raise hug.InputError(
            "day", "Choose a day supported by this computer."
        ) from None

    if stop <= start:
        raise hug.InputError("day", "Choose a day that exists in this time zone.")

    count = total = 0
    cursor = None
    while True:
        page = entries.recent(
            cursor=cursor,
            limit=100,
            where={"task": task} if task else {},
            between={"occurred": (start, stop)},
        )
        count += len(page.items)
        total += sum(entry.quantity for entry in page.items)
        cursor = page.next_cursor
        if cursor is None:
            return f"{day} · Entries {count} · Total quantity {total}"

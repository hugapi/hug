"""Foreground recurrence with persisted occurrence identity."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from hug.schedule import next_due


def every(seconds):
    interval = timedelta(seconds=seconds)
    if interval <= timedelta():
        raise ValueError("Choose a positive interval")

    def mark(fn):
        fn.__hug_next__ = lambda after: next_due(
            datetime(1970, 1, 1, tzinfo=UTC), every=interval, after=after
        )
        return fn

    return mark


def cron(expression, *, zone):
    tz = ZoneInfo(zone)
    fields = expression.split()
    if len(fields) != 5:
        raise ValueError("Use minute hour day month weekday")

    def field(text, lo, hi):
        if text == "*":
            return set(range(lo, hi + 1))
        values = set(map(int, text.split(",")))
        if min(values) < lo or max(values) > hi:
            raise ValueError("Cron value out of range")
        return values

    limits = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 6)]
    groups = [field(text, *bounds) for text, bounds in zip(fields, limits, strict=True)]

    if fields[4] == "*" and not any(
        day <= limit
        for month, limit in enumerate(
            [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], 1
        )
        if month in groups[3]
        for day in groups[2]
    ):
        raise ValueError("No valid calendar date for cron expression")

    def next_time(after):
        cursor = after.astimezone(UTC).replace(second=0, microsecond=0)
        for _ in range(366 * 24 * 60 * 5):
            cursor += timedelta(minutes=1)
            wall = cursor.astimezone(tz)
            if (
                wall.fold
                or wall.minute not in groups[0]
                or wall.hour not in groups[1]
                or wall.month not in groups[3]
            ):
                continue
            day = wall.day in groups[2]
            weekday = wall.isoweekday() % 7 in groups[4]
            if (day and weekday) if "*" in (fields[2], fields[4]) else (day or weekday):
                return cursor
        raise ValueError("No occurrence in five years")

    def mark(fn):
        fn.__hug_next__ = next_time
        return fn

    return mark


def tick(queue, now):
    """Coalesce missed ticks and skip active work. Never install a timer."""
    for name, fn in queue.functions.items():
        if not hasattr(fn, "__hug_next__"):
            continue
        with queue.transaction(read=True) as db:
            current = db.execute(
                "select due from timers where name=?", (name,)
            ).fetchone()
        if current and current[0] > now.timestamp():
            continue
        following = fn.__hug_next__(now).timestamp()
        with queue.transaction() as db:
            saved = db.execute(
                "select due from timers where name=?", (name,)
            ).fetchone()
            if not saved:
                db.execute(
                    "insert into timers values(?,?)",
                    (name, following),
                )
                continue
            due = saved[0]
            if now.timestamp() < due:
                continue
            busy = db.execute(
                """with recursive previous(id) as (
                    select id from jobs where name=?
                    union
                    select parent.value from previous
                    join jobs on jobs.id=previous.id
                    join json_each(jobs.request,'$[2]') as parent
                )
                select 1 from previous join jobs using(id)
                where state in ('running','queued','uncertain') limit 1""",
                (name,),
            ).fetchone()
            if busy:
                db.execute(
                    "update timers set due=? where name=?",
                    (following, name),
                )
                continue
        queue.submit(fn, idempotency_key=f"tick/{name}/{due}")
        with queue.transaction() as db:
            db.execute(
                "update timers set due=? where name=? and due=?",
                (following, name, due),
            )

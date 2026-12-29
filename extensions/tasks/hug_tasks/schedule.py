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
        values = set()
        for part in text.split(","):
            span, sep, step = part.partition("/")
            if sep and (not step.isdecimal() or int(step) < 1):
                raise ValueError("Choose a positive cron step")
            if span == "*":
                start, end = lo, hi
            else:
                first, dash, last = span.partition("-")
                if (
                    not first.isdecimal()
                    or (dash and not last.isdecimal())
                    or (sep and not dash)
                ):
                    raise ValueError("Use numeric cron fields, ranges or */step")
                start, end = int(first), int(last or first)
            if not lo <= start <= end <= hi:
                raise ValueError("Cron value out of range")
            values.update(range(start, end + 1, int(step or 1)))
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
        if after.utcoffset() is None:
            raise ValueError("Supply a timezone-aware instant")
        instant = after.astimezone(UTC)
        local = instant.astimezone(tz)
        midnight = local.replace(hour=0, minute=0, second=0, microsecond=0, fold=0)
        # Leap days can be eight years apart at a century boundary.
        for offset in range(366 * 9):
            date = midnight + timedelta(days=offset)
            if date.month not in groups[3]:
                continue
            day = date.day in groups[2]
            weekday = date.isoweekday() % 7 in groups[4]
            matches = (
                (day and weekday) if "*" in (fields[2], fields[4]) else (day or weekday)
            )
            if not matches:
                continue
            for hour in sorted(groups[1]):
                for minute in sorted(groups[0]):
                    wall = date.replace(hour=hour, minute=minute, fold=0)
                    if wall <= local:
                        continue
                    candidate = wall.astimezone(UTC)
                    # A nonexistent wall time does not survive a round trip.
                    if candidate > instant and candidate.astimezone(tz) == wall:
                        return candidate
        raise ValueError("No occurrence in nine years")

    def mark(fn):
        fn.__hug_next__ = next_time
        return fn

    return mark


def tick(queue, now):
    """Coalesce missed ticks and skip active work. Never install a timer."""
    if now.utcoffset() is None:
        raise ValueError("Supply a timezone-aware instant")
    for name, fn in tuple(queue.functions.items()):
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
                    union
                    select submissions.child from previous
                    join submissions on submissions.parent=previous.id
                )
                select 1 from previous join jobs using(id)
                where state in ('running','queued','uncertain') limit 1""",
                (name,),
            ).fetchone()
            key = f"tick/{name}/{due}"
            # Older workers could commit the graph before advancing the timer.
            # An occurrence belongs to the schedule even after its actor changes.
            if (
                not busy
                and not db.execute(
                    """select 1 from jobs where name=? and json_extract(dedup,'$[1]')=?
                   and json_extract(dedup,'$[2]')=? limit 1""",
                    (name, key, name),
                ).fetchone()
            ):
                queue._submit(fn, {}, {}, key, transaction=db)
            db.execute(
                "update timers set due=? where name=?",
                (following, name),
            )

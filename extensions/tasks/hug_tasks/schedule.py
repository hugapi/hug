"""Foreground recurrence with persisted occurrence identity."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from .queue import Queue


def _recurrence(rule, next_time):
    def mark(fn):
        if hasattr(fn, "__queue_next__"):
            raise ValueError("Choose one recurrence per task")
        fn.__queue_next__ = next_time
        fn.__queue_recurrence__ = rule
        return fn

    return mark


def every(seconds):
    interval = timedelta(seconds=seconds)
    if interval <= timedelta():
        raise ValueError("Choose a positive interval")

    def next_time(after):
        if after.utcoffset() is None:
            raise ValueError("Supply a timezone-aware instant")
        start = datetime(1970, 1, 1, tzinfo=UTC)
        try:
            return start + ((after - start) // interval + 1) * interval
        except OverflowError:
            raise ValueError("The next occurrence is outside the calendar") from None

    return _recurrence(f"every {interval // timedelta(microseconds=1)}us", next_time)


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

    return _recurrence(f"cron {' '.join(fields)} {tz.key}", next_time)


@dataclass(frozen=True)
class Timer:
    """One local scheduler snapshot. Legacy rows have no recorded rule."""

    name: str
    due: float
    rule: str | None
    revision: int
    _queue: Queue = field(repr=False)


def _timer(queue, db, name):
    row = db.execute(
        "select name,due,rule,revision from timers where name=?", (name,)
    ).fetchone()
    return Timer(*row, _queue=queue) if row else None


def inspect_timer(queue: Queue, name: str) -> Timer | None:
    """Inspect a private timer by task name, even before the first job."""
    with queue.transaction(read=True) as db:
        return _timer(queue, db, name)


def _busy(db, name):
    return db.execute(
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


def replace_timer(queue: Queue, expected: Timer, fn, *, after: datetime) -> Timer:
    """Replace a reviewed timer, explicitly skipping through the given instant."""
    if not isinstance(expected, Timer) or expected._queue is not queue:
        raise ValueError("Review the timer on this queue first")
    policy = getattr(fn, "__queue_task__", None)
    if (
        not policy
        or not hasattr(fn, "__queue_recurrence__")
        or policy.name != expected.name
    ):
        raise ValueError("Supply the scheduled task matching the reviewed timer")
    following = fn.__queue_next__(after).timestamp()
    replacement = Timer(
        expected.name, following, fn.__queue_recurrence__, expected.revision + 1, queue
    )
    with queue.transaction() as db:
        if _timer(queue, db, expected.name) != expected:
            raise ValueError("Timer changed. Review it again before replacing it")
        if _busy(db, expected.name):
            raise ValueError(
                "Resolve active or uncertain work before replacing a timer"
            )
        db.execute(
            "update timers set due=?, rule=?, revision=revision+1 where name=?",
            (following, replacement.rule, expected.name),
        )
    return replacement


def _check_rule(timer, rule):
    if timer.rule != rule:
        raise ValueError(
            f"Review timer for {timer.name} with hug_tasks.schedule.inspect_timer. "
            "The stored schedule is missing or differs. Use replace_timer to change it."
        )


def tick(queue, now):
    """Coalesce missed ticks and skip active work. Never install a timer."""
    if now.utcoffset() is None:
        raise ValueError("Supply a timezone-aware instant")
    scheduled = {
        name: fn
        for name, fn in tuple(queue.functions.items())
        if hasattr(fn, "__queue_next__")
    }
    if not scheduled:
        return
    instant = now.timestamp()
    pending = []
    # Check all registrations before submitting any part of this poll.
    with queue.transaction(read=True) as db:
        for name, fn in scheduled.items():
            current = _timer(queue, db, name)
            if current:
                _check_rule(current, fn.__queue_recurrence__)
                if current.due > instant:
                    continue
            pending.append(name)
    if not pending:
        return
    # Calendar calculations can be slow. Do them outside the write lock.
    targets = {
        name: scheduled[name].__queue_next__(now).timestamp() for name in pending
    }
    with queue.transaction() as db:
        for name, fn in scheduled.items():
            rule = fn.__queue_recurrence__
            saved = _timer(queue, db, name)
            if saved:
                _check_rule(saved, rule)
            if name not in targets:
                continue
            following = targets[name]
            if not saved:
                db.execute(
                    "insert into timers(name,due,rule) values(?,?,?)",
                    (name, following, rule),
                )
                continue
            due = saved.due
            if instant < due:
                continue
            key = f"tick/{name}/{due}"
            # Older workers could commit the graph before advancing the timer.
            # An occurrence belongs to the schedule even after its actor changes.
            if (
                not _busy(db, name)
                and not db.execute(
                    """select 1 from jobs where name=? and json_extract(dedup,'$[1]')=?
                   and json_extract(dedup,'$[2]')=? limit 1""",
                    (name, key, name),
                ).fetchone()
            ):
                queue._submit(fn, {}, {}, key, transaction=db, recurrence=rule)
            db.execute(
                "update timers set due=?, revision=revision+1 where name=?",
                (following, name),
            )

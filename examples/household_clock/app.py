"""Household Clock • a local, fictional journal for studio and renderer trials."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

import hug

hug.site(
    navigation=[
        ("Home", "/"),
        ("Journal", "/journal"),
        ("Timeline", "/timeline"),
        ("Activities", "/activities"),
    ]
)

Minutes = Annotated[int, hug.Range(ge=0, le=10080)]
Anchor = Literal["Start", "Finish"]


@dataclass
class Activity:
    name: Annotated[str, hug.Unique(case_sensitive=False)]
    icon: str
    unit: str
    minutes: int
    repeat: int
    anchor: str


db = hug.store.sqlite("demo.sqlite3")
activities = db.collection("activities", Activity)
ActivityID = Annotated[int, hug.Reference(activities, label="name")]


@dataclass
class Event:
    activity: ActivityID
    started: datetime
    finished: datetime | None
    unit: str
    quantity: str
    note: str
    state: str
    minutes: int
    review: Literal["Pending", "Checked"] = "Pending"


events = db.collection("events", Event)


def _activity_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise hug.InputError("name", "Enter a name.")
    return name


def create_activity(
    name: str,
    icon: str = "★",
    unit: str = "",
    minutes: Minutes = 0,
    repeat: Minutes = 0,
    anchor: Anchor = "Start",
):
    """Leave unit blank to count logs. Zero minutes means stopwatch."""
    name = _activity_name(name)
    activities.add(Activity(name, icon, unit.strip(), minutes, repeat, anchor))
    return "Activity saved"


def change_activity(
    entry: int,
    revision: int,
    name: str,
    icon: str,
    unit: str,
    minutes: Minutes,
    repeat: Minutes,
    anchor: Anchor,
):
    name = _activity_name(name)
    try:
        activities.update(
            entry,
            revision,
            name=name,
            icon=icon,
            unit=unit.strip(),
            minutes=minutes,
            repeat=repeat,
            anchor=anchor,
        )
    except hug.store.Conflict:
        raise hug.InputError(
            "revision", "Activity changed. Refresh and select it again."
        ) from None
    return "Activity updated"


def _snapshots(collection, cursor, limit):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise hug.InputError("limit", "Choose a limit from 1 to 100.")
    try:
        return collection.snapshots(cursor, limit)
    except ValueError as error:
        # Only translate the store's cursor refusal. Schema and data errors must surface.
        if not str(error).startswith("Invalid cursor."):
            raise
        raise hug.InputError(
            "cursor", "Use the next cursor from the previous page."
        ) from None


def catalog(cursor: str | None = None, limit: int = 10):
    return _snapshots(activities, cursor, limit).map(
        lambda a: a.row(
            "name", "icon", "unit", "minutes", "repeat", "anchor", with_revision=True
        )
    )


def _quantity(unit, value):
    if not unit:
        if value:
            raise hug.InputError("quantity", "This activity counts logs only.")
        return ""
    try:
        amount = Decimal(value)
    except InvalidOperation:
        amount = None
    if (
        amount is None
        or not amount.is_finite()
        or amount < 0
        or amount > 999999
        or amount.as_tuple().exponent < -3
    ):
        raise hug.InputError(
            "quantity",
            f"Enter a non-negative amount in {unit}, up to 999999 with at most three decimal places.",
        )
    return format(amount, "f")


def record(
    activity: ActivityID,
    action: Literal["Log", "Start"] = "Log",
    quantity: str = "",
    note: str = "",
    minutes_ago: Minutes = 0,
):
    """Choose an activity. For a timer, enter the amount when you finish."""
    settings = activities.get(activity).record
    started = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    if action == "Start" and quantity:
        raise hug.InputError("quantity", "Leave blank until finished.")
    finished = started if action == "Log" else None
    amount = _quantity(settings.unit, quantity) if finished else ""
    events.add(
        Event(
            activity,
            started,
            finished,
            settings.unit,
            amount,
            note,
            "Done" if finished else "Running",
            settings.minutes,
        )
    )
    return "Logged" if finished else "Timer started"


def _linked_events():
    # Read each event page first. Another client may just have added both
    # an activity and its first log. Resolve each ID once per refresh.
    settings = {}
    cursor = None
    while True:
        page = events.snapshots(cursor, 100)
        missing = {item.record.activity for item in page.items} - settings.keys()
        if missing:
            settings.update(activities.get_many(missing))
        for item in page.items:
            event = item.record
            yield event, settings[event.activity].record
        cursor = page.next_cursor
        if cursor is None:
            return


def _time(value):
    return value.astimezone().isoformat(timespec="seconds", sep=" ")


def recent(cursor: str | None = None, limit: int = 8):
    page = _snapshots(events, cursor, limit)
    related = activities.get_many(e.record.activity for e in page.items)

    def row(item):
        e = item.record
        a = related[e.activity].record
        return item.row(
            "state",
            "quantity",
            "unit",
            "note",
            "review",
            with_revision=True,
            activity=a.icon + " " + a.name,
            started=_time(e.started),
            finished=_time(e.finished) if e.finished else "",
        )

    return page.map(row)


def _instant(value, previous, field):
    if previous and value == _time(previous):
        return previous
    try:
        instant = datetime.fromisoformat(value)
        if instant.tzinfo:
            return instant.astimezone(UTC)
    except (ValueError, OverflowError):
        pass
    raise hug.InputError(field, "Use a date and time including the UTC offset.")


def correct(
    entry: int,
    revision: int,
    state: Literal["Running", "Done", "Cancelled"],
    started: str,
    finished: str,
    quantity: str,
    note: str,
    review: Literal["Pending", "Checked"],
):
    """Choose a row. Set Done to finish or Cancelled to exclude it from totals."""
    current = events.get(entry).record
    if current.state == "Cancelled" or (current.finished and state == "Running"):
        raise hug.InputError("state", "Cannot reopen a completed or cancelled entry.")
    if state == "Running" and review == "Checked":
        raise hug.InputError("review", "Finish the timer before checking this entry.")
    if state == "Running" and quantity:
        raise hug.InputError("quantity", "Finish to add an amount.")
    start = _instant(started, current.started, "started")
    end = _instant(finished, current.finished, "finished") if finished else None
    now = datetime.now(UTC)
    if state == "Running" and end:
        raise hug.InputError("finished", "Choose Done before entering the finish.")
    if state == "Done":
        end = end or current.finished or now
        quantity = _quantity(current.unit, quantity)
    elif state == "Cancelled":
        quantity = current.quantity
        start, end = current.started, current.finished
    if not start <= (end or now) <= now:
        raise hug.InputError(
            "started", "Check the order of the times and avoid future dates."
        )
    try:
        events.update(
            entry,
            revision,
            state=state,
            started=start,
            finished=end,
            quantity=quantity,
            note=note,
            review=review,
        )
    except hug.store.Conflict:
        raise hug.InputError(
            "revision", "Entry changed. Refresh and select it again."
        ) from None
    return "Entry updated"


def _offset(cursor, limit):
    if type(limit) is not int or limit < 1:
        raise hug.InputError("limit", "Choose at least one row.")
    if cursor is None:
        return 0
    if (
        type(cursor) is not str
        or not 1 <= len(cursor) <= 19
        or not cursor.isascii()
        or not cursor.isdecimal()
        or cursor.startswith("0")
        or int(cursor) >= 2**63
    ):
        raise hug.InputError("cursor", "Use the next cursor from the previous page.")
    return int(cursor)


def _page(rows, offset, limit):
    after = offset + limit
    return hug.Page(rows[offset:after], str(after) if after < len(rows) else None)


def timers(cursor: str | None = None, limit: int = 20):
    offset = _offset(cursor, limit)
    now = datetime.now(UTC)
    due = {}
    rows = []
    for e, a in _linked_events():
        if e.state == "Cancelled":
            continue
        if e.state == "Running":
            elapsed = int((now - e.started).total_seconds())
            left = e.minutes * 60 - elapsed
            value = (
                f"{abs(left)} s " + ("left" if left > 0 else "over")
                if e.minutes
                else f"{elapsed} s elapsed"
            )
            rows.append({"activity": a.name, "status": value})
        anchor = e.started if a.anchor == "Start" else e.finished
        if (
            anchor
            and a.repeat
            and (e.activity not in due or anchor > due[e.activity][0])
        ):
            due[e.activity] = (anchor, a)
    for t, a in due.values():
        rows.append(
            {
                "activity": a.name,
                "status": "Due " + _time(t + timedelta(minutes=a.repeat)),
            }
        )
    return _page(rows, offset, limit)


def timeline(
    cursor: str | None = None,
    limit: int = 20,
    *,
    period: Literal["Day", "Week", "Month"] = "Day",
    window: Literal["Current", "Previous"] = "Current",
    notes: Literal["All", "With note", "No note"] = "All",
    review: Literal["All", "Pending", "Checked"] = "All",
):
    """Completed entries by local finish time. Keep each original unit separate."""
    offset = _offset(cursor, limit)
    today = date.today()
    start = {
        "Day": today,
        "Week": today - timedelta(days=(today.weekday() + 1) % 7),
        "Month": today.replace(day=1),
    }[period]
    if window == "Previous":
        today = start - timedelta(days=1)
        start = {
            "Day": today,
            "Week": today - timedelta(days=6),
            "Month": today.replace(day=1),
        }[period]
    groups = {}
    for e, a in _linked_events():
        if e.state != "Done":
            continue
        if review != "All" and e.review != review:
            continue
        if notes != "All" and bool(e.note.strip()) != (notes == "With note"):
            continue
        when = e.finished.astimezone()
        if not start <= when.date() <= today:
            continue
        # Keep the UTC offset when ordering the repeated hour on a 25-hour day.
        bucket = (
            when.replace(minute=0, second=0, microsecond=0)
            if period == "Day"
            else when.date()
        )
        key = (bucket, a.name, e.unit, e.activity)
        count, total = groups.get(key, (0, Decimal(0)))
        groups[key] = (count + 1, total + Decimal(e.quantity or "0"))
    rows = [
        {
            "time": k[0].strftime("%H:00 %Z" if period == "Day" else "%Y-%m-%d"),
            "activity": k[1],
            "logs": n,
            "amount": format(total, "f") if k[2] else "—",
            "unit": k[2],
        }
        for k, (n, total) in sorted(groups.items())
    ]
    return _page(rows, offset, limit)


@hug.page("/")
def home():
    add = hug.form(record, clear_on_success=["quantity", "note"])
    return hug.column(
        hug.heading("Household Clock"),
        add,
        hug.table(
            timers,
            columns=["activity", "status"],
            refresh_on=add.success,
            refresh_every=5,
        ),
        hug.link("Finish or correct an entry", "/journal"),
    )


@hug.page("/journal")
def journal():
    change = hug.form(correct)
    return hug.column(
        hug.heading("Journal"),
        hug.table(
            recent,
            columns=[
                "entry",
                "revision",
                "activity",
                "state",
                "started",
                "finished",
                "quantity",
                "unit",
                "note",
                "review",
            ],
            page_size=8,
            refresh_on=change.success,
            edit=change.from_row(
                identity="entry",
                revision="revision",
                fields={
                    "state": "state",
                    "quantity": "quantity",
                    "note": "note",
                    "review": "review",
                    "started": "started",
                    "finished": "finished",
                },
            ),
        ),
        change,
    )


@hug.page("/timeline")
def history():
    return hug.column(
        hug.heading("Timeline"),
        hug.table(
            timeline,
            columns=["time", "activity", "logs", "amount", "unit"],
            filters=["period", "window", "notes", "review"],
        ),
    )


@hug.page("/activities")
def manage():
    create = hug.form(create_activity, clear_on_success=["name"])
    edit = hug.form(change_activity)
    return hug.column(
        hug.heading("Activities"),
        create,
        hug.table(
            catalog,
            columns=[
                "entry",
                "revision",
                "name",
                "icon",
                "unit",
                "minutes",
                "repeat",
                "anchor",
            ],
            refresh_on=(create.success, edit.success),
            edit=edit.from_row(
                identity="entry",
                revision="revision",
                fields={
                    "name": "name",
                    "icon": "icon",
                    "unit": "unit",
                    "minutes": "minutes",
                    "repeat": "repeat",
                    "anchor": "anchor",
                },
            ),
        ),
        edit,
    )

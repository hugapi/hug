from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal

import hug

Positive = Annotated[int, hug.Range(ge=1)]


@dataclass
class Session:
    recorded: datetime
    activity: str
    minutes: int
    note: str


sessions = hug.store.sqlite("practice.sqlite3").collection("sessions", Session)


def record(activity: Literal["Sketch", "Read"], minutes: Positive = 10, note: str = ""):
    """Save a practice session."""
    entry = sessions.add(Session(datetime.now(UTC), activity, minutes, note))
    return f"Saved entry {entry}."


def correct(entry: Positive, revision: Positive, minutes: Positive):
    """Only the practice time changes."""
    try:
        sessions.update(entry, revision, minutes=minutes)
        return f"Updated entry {entry}."
    except hug.store.Conflict:
        raise hug.InputError(
            "revision", "Check the latest entry and revision."
        ) from None


def _row(item):
    event = item.record
    return {
        "entry": item.id,
        "revision": item.revision,
        "activity": event.activity,
        "minutes": event.minutes,
        "note": event.note,
        "time": event.recorded.astimezone().strftime("%b %d %H:%M"),
    }


def recent(cursor=None, limit=5):
    return sessions.snapshots(cursor, limit).map(_row)


@hug.page("/")
def practice():
    add = hug.form(record, clear_on_success=["note"])
    edit = hug.form(correct)
    return hug.column(
        hug.heading("Practice journal"),
        hug.row(add, edit),
        hug.table(
            recent,
            columns=["entry", "revision", "time", "activity", "minutes", "note"],
            page_size=5,
            refresh_on=(add.success, edit.success),
            edit=edit.from_row(
                identity="entry", revision="revision", fields={"minutes": "minutes"}
            ),
        ),
    )

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import hug

Positive = Annotated[int, hug.Range(ge=1)]


@dataclass
class Entry:
    task: str
    quantity: int
    note: str
    occurred: datetime
    recorded: datetime


entries = hug.store.sqlite("workshop.sqlite3").collection("entries", Entry)


def record(
    task: Literal["Cut", "Sand", "Paint"],
    quantity: Positive = 1,
    note: str = "",
    minutes_ago: Annotated[int, hug.Range(ge=0, le=1440)] = 0,
):
    """Leave minutes ago at zero for now, or enter up to 24 hours."""
    now = datetime.now(UTC)
    occurred = now - timedelta(minutes=minutes_ago)
    number = entries.add(Entry(task, quantity, note, occurred, now))
    return f"Saved entry {number}."


def correct(entry: Positive, revision: Positive, new_quantity: Positive):
    """Copy the entry and revision from Recent. Only the quantity changes."""
    try:
        entries.update(entry, revision, quantity=new_quantity)
    except hug.store.Conflict:
        raise hug.InputError(
            "revision", "Refresh Recent and check the entry and revision."
        ) from None
    return f"Corrected entry {entry}."


def recent(cursor=None, limit=5):
    page = entries.snapshots(cursor=cursor, limit=limit)
    rows = []
    for item in page.items:
        event = item.record
        rows.append(
            {
                "entry": item.id,
                "revision": item.revision,
                "local_time": event.occurred.astimezone().strftime("%b %d · %H:%M %Z"),
                "task": event.task,
                "quantity": event.quantity,
                "note": event.note,
            }
        )
    return hug.Page(rows, page.next_cursor)


@hug.page("/")
def workshop():
    add = hug.form(
        record,
        button="Record activity",
        clear_on_success=["note", "minutes_ago"],
        focus_on_success="task",
    )
    edit = hug.form(correct, button="Correct quantity", focus_on_success="entry")
    return hug.column(
        hug.heading("Workshop"),
        add,
        hug.table(
            recent,
            columns=["entry", "revision", "local_time", "task", "quantity", "note"],
            page_size=5,
            refresh_on=(add.success, edit.success),
        ),
        hug.heading("Correct a quantity", level=2),
        edit,
    )

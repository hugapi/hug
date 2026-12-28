"""Fictional workshop. The local app uses SQLite, with no network or sign-in."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal

import hug
from hug import sync


@dataclass
class Activity:
    title: str
    archived: bool = False


@dataclass
class Person:
    name: str


db = hug.store.sqlite("workshop.sqlite3")
activities = db.collection("activities", Activity)
people = db.collection("people", Person)
ActivityID = Annotated[
    int, hug.Reference(activities, label="title", archived="archived")
]
PersonID = Annotated[int, hug.Reference(people, label="name")]


@dataclass
class Event:
    activity: ActivityID
    person: PersonID
    occurred: datetime
    note: str = ""


events = db.collection("events", Event)
model = sync.model(activities, people, events)


def create_activity(title: Annotated[str, hug.NonEmpty()]):
    return activities.add(Activity(title))


def create_person(name: Annotated[str, hug.NonEmpty()]):
    return people.add(Person(name))


def record(activity: ActivityID, person: PersonID, note: str = ""):
    return events.add(Event(activity, person, datetime.now(UTC), note))


Positive = Annotated[int, hug.Range(ge=1)]


def correct_note(event: Positive, note_revision: Positive, note: str = ""):
    """Change only the selected event. An empty note returns it to No note."""
    try:
        events.update(event, note_revision, note=note)
    except hug.store.Conflict:
        raise hug.InputError(
            "note_revision", "Refresh and reopen the event before editing its note."
        ) from None
    return f"Updated event {event}."


def rename(entry: Positive, revision: Positive, title: Annotated[str, hug.NonEmpty()]):
    try:
        activities.update(entry, revision, title=title)
    except hug.store.Conflict:
        raise hug.InputError(
            "revision", "Refresh the table and check the revision."
        ) from None
    return "Renamed"


def recent(cursor=None, limit=10, *, show: Literal["All", "No note"] = "All"):
    where = {"note": ""} if show == "No note" else {}
    with db.transaction():
        rows = events.snapshots(cursor, limit, where=where)
        projects = activities.get_many(row.record.activity for row in rows.items)
        members = people.get_many(row.record.person for row in rows.items)
        return rows.map(
            lambda row: {
                "event": row.id,
                "time": row.record.occurred.astimezone().strftime("%Y-%m-%d %H:%M"),
                "note_revision": row.revision,
                "activity": projects[row.record.activity].record.title,
                "activity_id": row.record.activity,
                "revision": projects[row.record.activity].revision,
                "person": members[row.record.person].record.name,
                "note": row.record.note,
            }
        )


@hug.page("/")
def journal():
    add = hug.form(record, clear_on_success=["note"])
    edit = hug.form(rename, button="Rename activity")
    correction = hug.form(correct_note, button="Save note")
    return hug.column(
        hug.heading("Workshop journal"),
        hug.text("Add each activity and person once, then choose them for each visit."),
        hug.row(hug.form(create_activity), hug.form(create_person)),
        add,
        hug.heading("Visit history", level=2),
        hug.text(
            "Choose No note to find unfinished entries. Edit a row to add a note."
        ),
        hug.table(
            recent,
            columns=[
                "time",
                "person",
                "activity",
                "note",
                "event",
                "note_revision",
                "activity_id",
                "revision",
            ],
            filters=["show"],
            page_size=10,
            refresh_on=(add.success, edit.success, correction.success),
            edit=correction.from_row(
                identity="event", revision="note_revision", fields={"note": "note"}
            ),
        ),
        correction,
        hug.heading("Rename an activity", level=2),
        hug.text(
            "Enter the Activity ID as Entry and use Revision. All linked visits change."
        ),
        edit,
    )

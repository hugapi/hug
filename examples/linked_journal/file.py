"""Fictional workshop. The local app uses SQLite, with no network or sign-in."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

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


def create_activity(title: str):
    return activities.add(Activity(title))


def create_person(name: str):
    return people.add(Person(name))


def record(activity: ActivityID, person: PersonID, note: str = ""):
    return events.add(Event(activity, person, datetime.now(UTC), note))


def rename(entry: int, revision: int, title: str):
    activities.update(entry, revision, title=title)
    return "Renamed"


def recent(cursor=None, limit=10):
    with db.transaction():
        rows = events.snapshots(cursor, limit)
        projects = activities.get_many(row.record.activity for row in rows.items)
        members = people.get_many(row.record.person for row in rows.items)
        return rows.map(
            lambda row: {
                "event": row.id,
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
    edit = hug.form(rename)
    return hug.column(
        hug.heading("Workshop journal"),
        hug.row(hug.form(create_activity), hug.form(create_person)),
        add,
        hug.table(
            recent,
            columns=["event", "activity", "activity_id", "revision", "person", "note"],
            page_size=10,
            refresh_on=(add.success, edit.success),
        ),
        edit,
    )

"""Private disposable Ari cache from rehearse.exercise. No automatic sync."""

from datetime import UTC, datetime
from typing import Annotated

from file import Activity, Event, Person, model

import hug
from hug import sync

cache = sync.replica("ari.db", "journal", model, household="studio", subject="ari")
projects = cache.collection(Activity)
members = cache.collection(Person)
history = cache.collection(Event)
ProjectID = Annotated[int, hug.Reference(projects, label="title", archived="archived")]
MemberID = Annotated[int, hug.Reference(members, label="name")]


def capture(activity: ProjectID, person: MemberID, note: str = ""):
    history.add(Event(activity, person, datetime.now(UTC), note))
    return "Pending on this device"


def entries(cursor=None, limit=10):
    rows = history.snapshots(cursor, limit)
    activities = projects.get_many(row.record.activity for row in rows.items)
    people = members.get_many(row.record.person for row in rows.items)
    return rows.map(
        lambda row: {
            "activity": activities[row.record.activity].record.title,
            "person": people[row.record.person].record.name,
            "note": row.record.note,
        }
    )


@hug.page("/")
def local_cache():
    add = hug.form(capture, clear_on_success=["note"])
    return hug.column(
        hug.heading("Workshop · Ari’s local copy"),
        hug.text("Includes pending records. Synchronization is separate."),
        add,
        hug.table(
            entries,
            columns=["activity", "person", "note"],
            page_size=10,
            refresh_on=add.success,
        ),
    )

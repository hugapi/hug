"""Two approved members can see and correct every session in this workshop."""

import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

import hug


def identify(request) -> str:
    keys = {
        name: os.environ.get(f"WORKSHOP_{name.upper()}", "") for name in ("Kim", "Jo")
    }
    supplied = request.authorization or ""
    if not supplied.isascii() or keys["Kim"] == keys["Jo"]:
        raise PermissionError
    if all(key and key.isascii() for key in keys.values()):
        for member, key in keys.items():
            if secrets.compare_digest(supplied, key):
                if Path(f"{member}.revoked").exists():
                    raise PermissionError
                return member
    raise PermissionError


@dataclass
class Project:
    title: str
    created_by: str


db = hug.store.sqlite("workshop.sqlite3")
projects = db.collection("projects", Project)
ProjectID = Annotated[int, hug.Reference(projects, label="title")]


@dataclass
class Session:
    project: ProjectID
    task: str
    started: datetime
    started_by: str
    edited_by: str
    note: str = ""
    completed: datetime | None = None


def check_time(before, after):
    if before.completed and after.completed != before.completed:
        raise hug.InputError("status", "Completed sessions cannot reopen.")
    if after.completed and after.completed < after.started:
        raise hug.InputError("status", "Check the clock before finishing.")


sessions = db.collection("sessions", Session, check_update=check_time)

Positive = Annotated[int, hug.Range(ge=1)]


def create_project(title: Annotated[str, hug.NonEmpty()], *, _actor):
    projects.add(Project(title, _actor))
    return "Project ready. Choose it below."


def start(
    project: ProjectID, task: Literal["Cut", "Sand", "Paint"], note: str = "", *, _actor
):
    sessions.add(Session(project, task, datetime.now(UTC), _actor, _actor, note))
    return "Started. Edit the row to finish."


@hug.require(
    lambda status, note: status != "Done" or bool(note.strip()),
    field="note",
    message="Leave a handoff note before finishing.",
)
def revise(
    entry: Positive,
    revision: Positive,
    status: Literal["Running", "Done"],
    note: str,
    *,
    _actor,
):
    try:
        current = sessions.get(entry).record
        end = (current.completed or datetime.now(UTC)) if status == "Done" else None
        sessions.update(entry, revision, completed=end, note=note, edited_by=_actor)
    except hug.store.Conflict:
        raise hug.InputError(
            "revision", "Refresh Recent and review the latest entry."
        ) from None
    return "Changes saved."


def _row(item):
    session = item.record
    return {
        "entry": item.id,
        "revision": item.revision,
        "project": projects.get(session.project).record.title,
        "task": session.task,
        "status": "Done" if session.completed else "Running",
        "started": session.started.astimezone().strftime("%b %d %H:%M %Z"),
        "completed": session.completed.astimezone().strftime("%b %d %H:%M %Z")
        if session.completed
        else "—",
        "started_by": session.started_by,
        "edited_by": session.edited_by,
        "note": session.note,
    }


def recent(
    cursor=None,
    limit=5,
    *,
    show: Literal["Everyone", "Started by me"] = "Everyone",
    _actor,
):
    where = {"started_by": _actor} if show == "Started by me" else {}
    return sessions.snapshots(cursor, limit, where=where).map(_row)


@hug.page("/", provide={"_actor": identify})
def workshop(*, _actor):
    begin = hug.form(start, button="Start session", clear_on_success=["note"])
    change = hug.form(revise, button="Save changes")
    return hug.column(
        hug.heading("Team workshop"),
        hug.text(
            f"Signed in as {_actor}. Refresh Recent to see other members’ changes."
        ),
        hug.text("If a save is interrupted, check Recent before submitting again."),
        hug.row(hug.form(create_project, clear_on_success=["title"]), begin),
        hug.table(
            recent,
            columns=[
                "entry",
                "revision",
                "project",
                "task",
                "status",
                "started",
                "completed",
                "started_by",
                "edited_by",
                "note",
            ],
            filters=["show"],
            page_size=5,
            refresh_on=(begin.success, change.success),
            edit=change.from_row(
                identity="entry",
                revision="revision",
                fields={"status": "status", "note": "note"},
            ),
        ),
        change,
    )

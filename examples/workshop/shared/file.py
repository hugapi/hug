"""Both workshop members may view and correct all entries in this one log."""

import json
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import hug

Positive = Annotated[int, hug.Range(ge=1)]

__all__ = []


def identify(request):
    scheme, _, token = (request.authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token or not token.isascii():
        raise PermissionError
    try:
        members = json.loads(Path("sessions.json").read_text(encoding="utf-8"))
        if not isinstance(members, dict):
            raise PermissionError
        matches = [
            name
            for name, session in members.items()
            if secrets.compare_digest(session["token"], token)
        ]
        if len(matches) != 1:
            raise PermissionError
        name = matches[0]
        expires = members[name]["expires"]
        if token in name or not time.time() < expires < float("inf"):
            raise PermissionError
        return name
    except (OSError, ValueError, TypeError, KeyError):
        raise PermissionError from None


@dataclass
class Job:
    note: str
    created_by: str
    updated_by: str
    _created: datetime


jobs = hug.store.sqlite("shared.sqlite3").collection("jobs", Job)


def record(note: Annotated[str, hug.NonEmpty()], *, _actor):
    jobs.add(Job(note, _actor, _actor, datetime.now(UTC)))


def correct(
    entry: Positive,
    revision: Positive,
    replacement: Annotated[str, hug.NonEmpty()],
    *,
    _actor,
):
    try:
        jobs.update(entry, revision, note=replacement, updated_by=_actor)
    except hug.store.Conflict:
        raise hug.InputError(
            "revision", "Refresh and review the latest revision."
        ) from None


def recent(cursor=None, limit=10, *, _actor):
    page = jobs.snapshots(cursor=cursor, limit=limit)
    return hug.Page(
        [
            {
                "entry": row.id,
                "revision": row.revision,
                "note": row.record.note,
                "created_by": row.record.created_by,
                "updated_by": row.record.updated_by,
            }
            for row in page.items
        ],
        page.next_cursor,
    )


@hug.page("/", provide={"_actor": identify})
def workshop(*, _actor):
    add = hug.form(record)
    edit = hug.form(correct)
    return hug.column(
        hug.heading(f"Workshop · {_actor}"),
        add,
        hug.table(
            recent,
            columns=["entry", "revision", "note", "created_by", "updated_by"],
            refresh_on=(add.success, edit.success),
        ),
        edit,
    )

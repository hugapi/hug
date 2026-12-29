"""One private observer. Refresh only public state and progress while open."""

from dataclasses import dataclass

from board import _controls
from hug_tasks.control import format_progress

import hug


@dataclass
class Activity:
    task: str
    state: str
    attempt: int
    progress: str


def activity(cursor: str | None = None, limit: int = 20) -> hug.Page[Activity]:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise hug.InputError("limit", "Choose 1 to 100 jobs.")
    if cursor is not None and (
        not isinstance(cursor, str)
        or not 1 <= len(cursor) <= 19
        or not cursor.isascii()
        or not cursor.isdecimal()
    ):
        raise hug.InputError("cursor", "Use the next page cursor.")
    jobs = _controls().activity("observer")
    start = int(cursor or "0")
    end = start + limit
    rows = [
        Activity(
            job["name"],
            job["state"],
            job["attempt"],
            format_progress(job["fraction"]),
        )
        for job in jobs[start:end]
    ]
    return hug.Page(rows, str(end) if end < len(jobs) else None)


@hug.page("/")
def monitor():
    return hug.column(
        hug.heading("Workflow activity"),
        hug.table(
            activity,
            columns=["task", "state", "attempt", "progress"],
            refresh_every=1,
        ),
    )

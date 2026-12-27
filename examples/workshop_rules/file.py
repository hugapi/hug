"""A local workshop log. Try Done without a handoff or an earlier finish."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

import hug


@hug.required_if(
    "status", equals="Done", field="handoff", message="Leave a handoff note."
)
@hug.not_before("started", field="finished", message="Check the finish date.")
@dataclass
class Job:
    title: str
    started: date
    status: Literal["Open", "Done"] = "Open"
    finished: date | None = None
    handoff: str = ""


_jobs = hug.store.sqlite("jobs.sqlite3").collection("jobs", Job)


def save(job: Job) -> str:
    """Store a job locally."""
    return f"Saved job {_jobs.add(job)}."


def recent() -> list[Job]:
    """Load the latest ten jobs."""
    return [item.record for item in _jobs.snapshots(limit=10).items]

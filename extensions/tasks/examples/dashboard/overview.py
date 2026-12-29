"""Show only task counts visible to this local observer."""

from collections import Counter

from board import _controls

import hug
from hug.extensions import Widget


@hug.page("/")
def overview():
    jobs = _controls().list("observer")
    states = Counter(job["state"] for job in jobs)
    return hug.column(
        hug.heading("Refresh overview"),
        Widget(
            "hug-tasks",
            "task_counts",
            f"{len(jobs)} visible jobs",
            {"states": dict(states)},
        ),
    )

"""Single-operator sample for private local sessions with synthetic data only."""

import json
from functools import cache
from pathlib import Path

from hug_tasks import Controls, Queue

_directory = Path(__file__).resolve().parent / ".hug-tasks"


@cache
def _queue():
    return Queue(_directory / "jobs.sqlite3")


def _controls():
    try:
        scope = json.loads((_directory / "scope.json").read_text())
    except (OSError, ValueError, RecursionError):
        scope = []
    allowed = (
        set(scope)
        if isinstance(scope, list) and all(isinstance(job, str) for job in scope)
        else set()
    )
    return Controls(
        _queue(),
        authorize=lambda actor, action, job: (
            job in allowed
            and (
                actor in {"operator", "observer"}
                and action in {"list", "inspect", "dependencies", "events", "schedule"}
                or actor == "operator"
                and action in {"result", "cancel", "retry", "resume"}
            )
        ),
        project_result=lambda actor, value: (
            value["rows"] if isinstance(value, dict) else value
        ),
    )


def board(command: str) -> str:
    """Enter list, activity or inspect, logs, dependencies, schedule, result, retry, resume or cancel with an ID."""
    return _controls().dashboard("operator", command)

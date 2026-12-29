"""Single-operator sample for private local sessions with synthetic data only."""

import json
from pathlib import Path

from hug_tasks import Controls, Queue


def _controls():
    directory = Path(__file__).resolve().parent / ".hug-tasks"
    try:
        scope = json.loads((directory / "scope.json").read_text())
    except (OSError, ValueError, RecursionError):
        scope = []
    allowed = (
        set(scope)
        if isinstance(scope, list) and all(isinstance(job, str) for job in scope)
        else set()
    )
    return Controls(
        Queue(directory / "jobs.sqlite3"),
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

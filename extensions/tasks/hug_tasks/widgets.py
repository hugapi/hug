"""Display a projected state count. These hooks have no queue or actor."""

import hug


def _counts(states):
    if not isinstance(states, dict) or any(
        name
        not in {
            "queued",
            "running",
            "blocked",
            "done",
            "failed",
            "cancelled",
            "uncertain",
            "reconciled",
            "incompatible",
        }
        or type(count) is not int
        or count < 0
        for name, count in states.items()
    ):
        raise ValueError("Expected public task states and nonnegative counts")
    return [f"{state.capitalize()} {count}" for state, count in sorted(states.items())]


def terminal(*, states):
    return hug.text("Jobs · " + (" | ".join(_counts(states)) or "None"))


def graphical(*, states):
    lines = _counts(states)
    return hug.column(
        hug.heading("Task status", level=2),
        *(hug.text(line) for line in lines or ["No jobs"]),
    )

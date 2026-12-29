"""A synthetic private workflow per invocation. No ambient operator privileges."""

from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from hug_tasks import Controls, Queue, checkpoint
from hug_tasks.control import format_progress
from hug_tasks.schedule import tick

import hug


@(
    hug.example(action="cancel")
    .named("Cancel")
    .returns("publish cancelled · 1 dependency · scheduled")
)
@hug.example(action="resume").named("Resume").returns("publish done · 100% · 3 rows")
@hug.example(action="history").named("History").returns("queued · blocked")
def manage(action: str) -> str:
    """Choose cancel, resume or history for a blocked publication."""
    if action not in {"cancel", "resume", "history"}:
        raise ValueError("Choose cancel, resume or history")

    @hug.task(repeatable=True)
    def fetch():
        if not checkpoint():
            checkpoint(True)
            raise ValueError("private partition path")
        return 3

    @hug.every(3600)
    @hug.workflow()
    @hug.depends(fetch)
    def publish():
        hug.progress(1, "private progress")
        return {"rows": 3, "detail": "private account"}

    with TemporaryDirectory() as folder:
        queue = Queue(Path(folder) / "jobs")
        future = queue.submit(publish)
        tick(queue, datetime.now(UTC))
        queue.drain()
        owner = object()
        controls = Controls(
            queue,
            authorize=lambda actor, operation, key: (
                actor is owner
                and key in future.jobs
                and operation
                in {
                    "inspect",
                    "dependencies",
                    "schedule",
                    "cancel",
                    "resume",
                    "retry",
                    "events",
                    "result",
                }
            ),
            project_result=lambda actor, value: value["rows"],
        )

        def request(operation, key=future.id):
            return controls.request(owner, operation, key)

        parents = request("dependencies")
        if action == "cancel":
            request("cancel")
            status = request("inspect")
            schedule = "scheduled" if request("schedule") else "unscheduled"
            return f"{status['name']} {status['state']} · {len(parents)} dependency · {schedule}"
        if action == "history":
            return " · ".join(e["kind"] for e in request("events"))
        request("retry", parents[0]["id"])
        queue.drain()
        request("resume")
        queue.drain()
        status = request("inspect")
        fraction = next(
            event["fraction"]
            for event in request("events")
            if event["kind"] == "progress"
        )
        return f"{status['name']} {status['state']} · {format_progress(fraction)} · {request('result')} rows"

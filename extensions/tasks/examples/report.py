"""A disposable local report. Each caller owns only the work created here."""

from pathlib import Path
from tempfile import TemporaryDirectory

from hug_tasks import Controls, Queue
from hug_tasks.control import format_progress

import hug


@hug.example(rows=3).named("Three rows").returns("done · 100% · 3 rows")
def report(rows: int) -> str:
    """Run a synthetic import and display only its public count."""
    if not 1 <= rows <= 100:
        raise ValueError("Choose 1 to 100 rows.")

    @hug.task()
    def refresh(count: int):
        for _ in hug.progress(range(count), "private partition"):
            pass
        return {"rows": count, "note": "private result"}

    with TemporaryDirectory() as folder:
        queue = Queue(Path(folder) / "report.db")
        owner = object()
        job = queue.submit(refresh, rows)
        view = Controls(
            queue,
            authorize=lambda actor, action, key: (
                actor is owner
                and key == job.id
                and action in {"inspect", "events", "result"}
            ),
            project_result=lambda actor, value: value["rows"],
        )
        queue.drain()
        events = list(view.follow(owner, job.id))
        progress = [e["fraction"] for e in events if e["kind"] == "progress"]
        status = view.request(owner, "inspect", job.id)["state"]
        total = view.request(owner, "result", job.id)
        return f"{status} · {format_progress(progress[-1])} · {total} rows"

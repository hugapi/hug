"""Seed one synthetic workflow in a disposable project. Run from this directory."""

import json
from datetime import UTC, datetime
from pathlib import Path

from hug_tasks import Queue, checkpoint
from hug_tasks.schedule import tick

import hug


@hug.task(repeatable=True)
def fetch() -> int:
    if not checkpoint():
        checkpoint(1)
        raise ValueError("private source path")
    return 3


@hug.every(3600)
@hug.workflow()
@hug.depends(fetch)
def publish() -> dict:
    hug.progress(1, "private partition")
    return {"rows": 3, "internal": "private account"}


if __name__ == "__main__":
    if Path(".hug-tasks").exists():
        raise SystemExit("Use a fresh disposable project")
    queue = Queue()
    publication = queue.submit(publish)
    tick(queue, datetime.now(UTC))
    queue.drain()
    Path(".hug-tasks/scope.json").write_text(json.dumps(sorted(publication.jobs)))
    print(json.dumps({row["name"]: row["id"] for row in queue.list()}))

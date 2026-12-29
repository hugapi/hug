"""Hold a real worker between progress events until the client observes each one."""

import json
from pathlib import Path

from hug_tasks import Queue, task

import hug


@task()
def partition():
    for value in (0.27, 0.63, 1):
        hug.progress(value, "private path")
        if value < 1:
            input()
    return "private output"


if __name__ == "__main__":
    queue = Queue()
    job = queue.submit(partition)
    Path(".hug-tasks/scope.json").write_text(json.dumps([job.id]))
    queue.run_one({job.id})
    assert job.result(0) == "private output"

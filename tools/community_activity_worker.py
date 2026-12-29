"""Run in an empty private project with the installed meter-demo wheel."""

import json
from pathlib import Path

from hug_tasks import Queue

import hug


@hug.task()
@hug.meter_demo()
def partition():
    for percent in (27, 63, 100):
        partition.measure(percent, 100)
        if percent < 100:
            input()  # The test releases us only after each client observes progress.
    return "private output"


if __name__ == "__main__":
    queue = Queue()
    job = queue.submit(partition)
    Path(".hug-tasks/scope.json").write_text(json.dumps([job.id]))
    queue.run_one({job.id})
    assert job.result(0) == "private output"

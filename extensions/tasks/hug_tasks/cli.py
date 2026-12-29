"""Local worker and management commands."""

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from hug.extensions import load_application

from .queue import Future, Queue
from .schedule import tick


def project(path):
    path = Path(path)
    source = path / "app.py" if path.is_dir() else path
    module = load_application(source)
    queue = Queue(source.parent / ".hug-tasks/jobs.sqlite3")
    for fn in vars(module).values():
        if (
            callable(fn)
            and getattr(fn, "__module__", None) == module.__name__
            and hasattr(fn, "__hug_task__")
        ):
            queue.register(fn)
    return queue


def task(args):
    parser = argparse.ArgumentParser(prog="hug task")
    parser.add_argument("function")
    parser.add_argument("inputs", nargs="*")
    parser.add_argument("--enqueue", action="store_true")
    parser.add_argument("--key")
    options = parser.parse_args(args)
    path, _, name = options.function.rpartition(":")
    queue = project(path or ".")
    if name not in queue.functions:
        raise ValueError("Choose a task in app.py or specify FILE.py:NAME")
    future = queue.submit(
        queue.functions[name], *options.inputs, idempotency_key=options.key
    )
    if options.enqueue:
        print(future.id)
        return
    while future.status() in ("running", "queued"):
        if not queue.run_one(future.jobs):
            time.sleep(0.05)
    print(json.dumps(future.result()))


def worker(args):
    parser = argparse.ArgumentParser(prog="hug worker")
    parser.add_argument("path")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--lease", type=float, default=30)
    options = parser.parse_args(args)
    queue = project(options.path)
    if not 0.1 <= options.lease <= 86400:
        raise ValueError("Lease must be 0.1 to 86400 seconds")
    queue.lease = options.lease
    while True:
        tick(queue, datetime.now(UTC))
        queue.drain(options.workers)
        if options.once:
            break
        time.sleep(0.2)


def tasks(args):
    parser = argparse.ArgumentParser(prog="hug tasks")
    parser.add_argument(
        "action",
        choices=["list", "inspect", "logs", "cancel", "retry"],
        nargs="?",
        default="list",
    )
    parser.add_argument("id", nargs="?")
    parser.add_argument("--ui", action="store_true")
    options = parser.parse_args(args)
    queue = Queue()
    if options.ui:
        print(
            "ID                                Task                State       Attempts"
        )
        for job in queue.list():
            print("{id}  {name:18}  {state:10}  {attempt}".format(**job))
        return
    if options.action == "list":
        print(json.dumps(queue.list()))
        return
    job = options.id
    row = queue.get(job)
    if options.action == "cancel":
        print(json.dumps(queue.cancel(job)))
    elif options.action == "logs":
        print(json.dumps(Future(queue, job).progress()))
    elif options.action == "retry":
        queue.retry(job)
    else:
        print(
            json.dumps(
                {
                    key: row[key]
                    for key in ("id", "name", "state", "attempt", "cancelled")
                }
            )
        )

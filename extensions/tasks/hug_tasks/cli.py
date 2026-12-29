"""Local worker and management commands."""

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from hug.extensions import implicit_functions, load_application, project_plan

from .queue import Future, Queue
from .queue import task as declare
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
    if not queue.functions:
        for fn in implicit_functions(module):
            queue.register(declare()(fn))
    return queue


def task(args):
    parser = argparse.ArgumentParser(prog="hug task")
    parser.add_argument("function")
    parser.add_argument("inputs", nargs="*")
    parser.add_argument("--enqueue", action="store_true")
    parser.add_argument("--key")
    options = parser.parse_args(args)
    path, _, name = options.function.rpartition(":")
    if name.startswith("@"):
        if path or options.inputs:
            raise ValueError("Project plans use app.py and their declared arguments")
        plan = project_plan("task", name[1:])
        queue = project(".")
        future = queue.submit_plan(plan, idempotency_key=options.key)
    else:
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
    parser.add_argument("path", nargs="?")
    parser.add_argument("--socket", type=Path)
    parser.add_argument("--job")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--lease", type=float, default=30)
    options = parser.parse_args(args)
    if options.socket is not None or options.job is not None:
        if (
            not options.socket
            or not options.job
            or options.path
            or options.workers != 1
            or options.lease != 30
        ):
            parser.error("Use --socket PATH --job ID for a single remote claim")
        from hug.use import Socket

        client = Socket(options.socket.resolve())
        claimed = client.run_job(options.job)
        if type(claimed) is not bool:
            raise ValueError("Unknown worker outcome. Inspect the job before retrying.")
        print(json.dumps(claimed))
        return
    if not options.path:
        parser.error("Supply a project path or --socket PATH --job ID")
    queue = project(options.path)
    if not 0.1 <= options.lease <= 86400:
        raise ValueError("Lease must be 0.1 to 86400 seconds")
    queue.lease = options.lease
    while True:
        tick(queue, datetime.now(UTC))
        queue.drain(options.workers)
        missing = {
            row["name"]
            for row in queue.list()
            if row["state"] == "queued" and row["name"] not in queue.functions
        }
        if missing:
            raise ValueError("No registered handler for " + ", ".join(sorted(missing)))
        if options.once:
            break
        time.sleep(0.2)


def tasks(args):
    parser = argparse.ArgumentParser(prog="hug tasks")
    parser.add_argument(
        "action",
        choices=[
            "list",
            "inspect",
            "logs",
            "cancel",
            "retry",
            "reconcile",
            "resume",
            "dependencies",
            "schedule",
        ],
        nargs="?",
        default="list",
    )
    parser.add_argument("id", nargs="?")
    parser.add_argument("--ui", action="store_true")
    parser.add_argument("--project", default=".")
    parser.add_argument("--receipt")
    options = parser.parse_args(args)
    queue = Queue(Path(options.project) / ".hug-tasks/jobs.sqlite3")
    if options.ui:
        return dashboard(queue)
    if options.action == "list":
        print(json.dumps(queue.list()))
        return
    job = options.id
    row = queue.get(job)
    if options.action == "cancel":
        print(json.dumps(queue.cancel(job)))
    elif options.action == "logs":
        print(json.dumps(Future(queue, job).progress()))
    elif options.action == "dependencies":
        print(json.dumps(queue.dependencies(job)))
    elif options.action == "schedule":
        print(json.dumps(queue.schedule(job)))
    elif options.action == "resume":
        queue.resume(job)
    elif options.action == "reconcile":
        queue.reconcile(job, receipt=options.receipt)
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


def dashboard(queue):
    """Keyboard-operated local view. Never expose payloads on refresh."""
    while True:
        jobs = queue.list()
        print(" #  Task                State         Attempt  Progress  ID")
        for index, job in enumerate(jobs, 1):
            events = queue.events(job["id"])
            value = next(
                (e["fraction"] for e in reversed(events) if e["kind"] == "progress"),
                None,
            )
            percent = "—" if value is None else f"{value:.0%}"
            print(
                f"{index:2}  {job['name']:18}  {job['state']:12}  {job['attempt']:7}  {percent:8}  {job['id']}"
            )
        if not sys.stdin.isatty():
            return
        try:
            command = input(
                "Refresh [Enter] | logs N | dependencies N | schedule N | cancel N | retry N | resume N | quit [q] > "
            ).split()
            if command in (["q"], ["quit"]):
                return
            if not command:
                continue
            if (
                len(command) != 2
                or command[0]
                not in {"logs", "cancel", "retry", "resume", "schedule", "dependencies"}
                or not 1 <= int(command[1]) <= len(jobs)
            ):
                raise ValueError("Choose a listed row")
            job = jobs[int(command[1]) - 1]["id"]
            if command[0] == "logs":
                print(json.dumps(queue.events(job)))
            elif command[0] == "dependencies":
                print(json.dumps(queue.dependencies(job)))
            elif command[0] == "schedule":
                print(json.dumps(queue.schedule(job)))
            elif command[0] == "resume":
                queue.resume(job)
            elif command[0] == "cancel":
                queue.cancel(job)
            else:
                queue.retry(job)
        except EOFError:
            return
        except ValueError as error:
            print(error)

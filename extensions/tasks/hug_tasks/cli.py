"""Worker and management commands for local queues and named Hug services."""

import argparse
import json
import os
import re
import sys
import time
from contextlib import nullcontext
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

import hug

from ._calls import implicit_functions, load_application, project_plan
from .control import dashboard_command, follow_service, format_progress
from .queue import Future, Queue, _validate_follow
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
            and hasattr(fn, "__queue_task__")
        ):
            queue.register(fn)
    if not queue.functions:
        for fn in implicit_functions(module):
            queue.register(declare()(fn))
    return queue


def _agreed(functions, yes):
    """Ask the person here, before anything is queued. Nobody is there later."""
    texts, seen = [], set()
    while functions:
        fn = functions.pop()
        if fn is None or fn in seen:
            continue
        seen.add(fn)
        functions.extend(getattr(fn, "__queue_parents__", ()))
        functions.append(getattr(fn, "__wrapped__", None))
        texts.append(vars(fn).get("__hug_action__", ("", ""))[1])
    for text in filter(None, texts):
        if yes:
            continue
        if not sys.stdin.isatty():
            raise ValueError(f"{text} Add --yes to confirm.")
        print(f"{text} Continue? [y/N] ", end="", file=sys.stderr, flush=True)
        if sys.stdin.readline().strip().lower() not in ("y", "yes"):
            raise ValueError("Stopped. Nothing was queued.")


def task(args):
    parser = argparse.ArgumentParser(prog="hug task", allow_abbrev=False)
    parser.add_argument("function")
    parser.add_argument("inputs", nargs="*")
    parser.add_argument("--enqueue", action="store_true")
    parser.add_argument("--key")
    parser.add_argument(
        "--yes", action="store_true", help="Agree to a task that asks first"
    )
    options = parser.parse_args(args)
    path, _, name = options.function.rpartition(":")
    if name.startswith("@"):
        if path or options.inputs:
            raise ValueError("Project plans use app.py and their declared arguments")
        plan = project_plan("task", name[1:])
        queue = project(".")
        _agreed([queue.functions.get(call.function) for call in plan], options.yes)
        future = queue.submit_plan(plan, idempotency_key=options.key)
    else:
        queue = project(path or ".")
        if name not in queue.functions:
            raise ValueError("Choose a task in app.py or specify FILE.py:NAME")
        _agreed([queue.functions[name]], options.yes)
        future = queue.submit_inputs(
            queue.functions[name], options.inputs, idempotency_key=options.key
        )
    if options.enqueue:
        print(future.id)
        return
    while future.status() in ("running", "queued"):
        if not queue.run_one(future.jobs):
            time.sleep(0.05)
    print(json.dumps(future.result()))


def _destination(parser):
    parser.add_argument(
        "--service",
        metavar="NAME",
        action="append",
        help="Trusted service name from Hug services.toml",
    )
    parser.add_argument(
        "--authorization-stdin",
        action="store_true",
        help="Read one Authorization header from a pipe for the named service",
    )


def _options(parser, args):
    options = parser.parse_args(args)
    if options.service is not None:
        if len(options.service) != 1 or not options.service[0].strip():
            parser.error("Choose one named service")
        options.service = options.service[0]
    elif options.authorization_stdin:
        parser.error("--authorization-stdin requires a named service")
    return options


def _service(options):
    use = hug.use  # Without hug-dev this says what to install.
    headers = None
    if options.authorization_stdin:
        if sys.stdin.isatty():
            raise ValueError("Pipe one Authorization header without displaying it")
        value = sys.stdin.buffer.readline(8193).removesuffix(b"\n").removesuffix(b"\r")
        if (
            not value.strip()
            or len(value) > 8192
            or not all(32 <= b < 127 for b in value)
        ):
            raise ValueError("Expected one nonempty ASCII Authorization header")
        headers = {"Authorization": value.decode("ascii")}

    # Resolve the destination once per command or interactive session. Later
    # config edits must not redirect a retained header or change the job store.
    @cache
    def connect():
        return use(options.service, headers=headers)

    return connect


def _operation(connect, operation, *, dashboard=False):
    from hug.use import ServiceError

    try:
        call = getattr(connect(), operation)
    except Exception:  # noqa: BLE001 - a backend may include credentials in errors
        raise ValueError(
            "Check the named Hug service and its reviewed interface"
        ) from None

    def read_failure():
        syntax = "watch ID OFFSET" if dashboard else "--after OFFSET"
        return ValueError(
            f"History read failed. Check the service and resume with {syntax}. "
            "Use the last complete event offset (0 to start over)."
        )

    def invoke(*arguments):
        try:
            return call(*arguments)
        except ServiceError as exc:
            if exc.response.status_code in (401, 403):
                raise ValueError("Task service denied access") from None
            if operation == "event_lines":
                raise read_failure() from None
            raise ValueError("Service error. Check the job before retrying.") from None
        except Exception:  # noqa: BLE001 - withhold destination data and never retry
            if operation == "event_lines":
                raise read_failure() from None
            raise ValueError(
                "Unknown remote outcome. Inspect the job before retrying."
            ) from None

    return invoke


def _remote_job(value):
    if not value or not re.fullmatch("[a-f0-9]{32}", value):
        raise ValueError("Supply a full task ID")
    return value


def worker(args):
    parser = argparse.ArgumentParser(prog="hug worker", allow_abbrev=False)
    _destination(parser)
    parser.add_argument("path", nargs="?")
    parser.add_argument(
        "--socket", type=Path, help="Claim one job through a private execution socket"
    )
    parser.add_argument("--job", help="Full ID to claim on a socket or named service")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--lease", type=float, default=30)
    options = _options(parser, args)
    if (
        options.service is not None
        or options.socket is not None
        or options.job is not None
    ):
        if (
            (options.service is None) == (options.socket is None)
            or options.path is not None
            or options.workers != 1
            or options.lease != 30
        ):
            parser.error(
                "Use --service NAME or --socket PATH with --job ID for one remote claim"
            )
        job = _remote_job(options.job)
        if options.socket is not None:
            claimed = hug.use.Socket(options.socket.resolve()).run_job(job)
        else:
            claimed = _operation(_service(options), "run_job")(job)
        if type(claimed) is not bool:
            raise ValueError("Unknown worker outcome. Inspect the job before retrying.")
        print(json.dumps(claimed))
        return
    if not options.path:
        parser.error(
            "Supply a project path or use --service NAME or --socket PATH with --job ID"
        )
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
    parser = argparse.ArgumentParser(prog="hug tasks", allow_abbrev=False)
    _destination(parser)
    parser.add_argument(
        "action",
        choices=[
            "list",
            "activity",
            "inspect",
            "result",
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
    parser.add_argument("--project")
    parser.add_argument("--receipt")
    parser.add_argument(
        "--follow",
        action="store_true",
        help="Stream logs as JSON lines until the job stops",
    )
    parser.add_argument(
        "--after", type=int, help="Skip this many events when following a job"
    )
    parser.add_argument(
        "--interval", type=float, help="Seconds between idle reads (default 0.2)"
    )
    options = _options(parser, args)
    interval = 0.2 if options.interval is None else options.interval
    if options.ui and (options.action != "list" or options.id is not None):
        parser.error("Use --ui without an action or ID")
    if options.interval is not None:
        if not options.follow and not options.ui:
            parser.error("Use --interval with --follow or --ui")
        _validate_follow(0, interval)
    if (options.follow or options.after is not None) and (
        not options.follow or options.action != "logs" or options.ui or not options.id
    ):
        parser.error("Use logs ID --follow [--after COUNT] [--interval SECONDS]")
    if options.service is not None:
        if (
            options.project is not None
            or options.receipt is not None
            or options.action == "reconcile"
        ):
            parser.error("Project and reconciliation options require a local queue")
        if options.follow:
            job = _remote_job(options.id)
            read = _operation(_service(options), "event_lines")
            for event in follow_service(
                read, job, offset=options.after or 0, interval=interval
            ):
                print(json.dumps(event), flush=True)
            return
        command = options.action
        if command not in ("list", "activity"):
            command += " " + _remote_job(options.id)
        elif options.id is not None:
            parser.error(f"{command} does not take a task ID")
        connect = _service(options)
        with _keyboard(options) as keyboard:
            return _service_dashboard(connect, command, keyboard, interval)
    if options.action == "result":
        parser.error(
            "Use --service for a projected result or Future.result() in trusted Python"
        )
    queue = Queue(Path(options.project or ".") / ".hug-tasks/jobs.sqlite3")
    if options.ui:
        return dashboard(queue, interval=interval)
    if options.action in ("list", "activity"):
        if options.id is not None:
            parser.error(f"{options.action} does not take a task ID")
        print(
            json.dumps(
                queue.activity() if options.action == "activity" else queue.list()
            )
        )
        return
    job = options.id
    row = queue.get(job)
    if options.action == "cancel":
        print(json.dumps(queue.cancel(job)))
    elif options.action == "logs":
        future = Future(queue, job)
        if options.follow:
            for event in future.follow(offset=options.after or 0, interval=interval):
                print(json.dumps(event), flush=True)
        else:
            print(json.dumps(future.progress()))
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


def _keyboard(options):
    if not options.ui:
        return nullcontext(None)
    if not options.authorization_stdin:
        return nullcontext(sys.stdin if sys.stdin.isatty() else None)
    # Never interpret a second line from a credential source as an action.
    if hasattr(os, "ctermid") and sys.stdout.isatty():
        try:
            return open(os.ctermid(), encoding="utf-8", errors="replace")
        except OSError:
            pass
    raise ValueError("Piped authorization with --ui requires a controlling terminal")


def _watch_offset(words):
    if len(words) == 2:
        return 0
    if len(words) == 3 and re.fullmatch("[0-9]{1,19}", words[2]):
        return int(words[2])
    raise ValueError("Use watch followed by a job and optional event offset")


def _watch(events, keyboard):
    try:
        print(
            "Watching history. Commands are ignored. Ctrl+C returns to the dashboard.",
            flush=True,
        )
        for event in events:
            fraction = event["fraction"]
            progress = "" if fraction is None else " " + format_progress(fraction)
            print(f"#{event['offset']} {event['kind']}{progress}", flush=True)
    except KeyboardInterrupt:
        print("\nStopped watching.")
    finally:
        # A command typed while watching must never run against a later
        # snapshot. Flush only this dashboard's input, never its output.
        if os.name == "posix":
            import termios

            termios.tcflush(keyboard, termios.TCIFLUSH)
        elif sys.platform == "win32":
            import msvcrt

            while msvcrt.kbhit():
                msvcrt.getwch()


def _service_dashboard(connect, command, keyboard, interval):
    while True:
        try:
            words = command.split()
            if words[:1] == ["watch"]:
                offset = _watch_offset(words)
                job = _remote_job(words[1])
                read = _operation(connect, "event_lines", dashboard=True)
                _watch(
                    follow_service(read, job, offset=offset, interval=interval),
                    keyboard,
                )
            else:
                action, job = dashboard_command(command)
                if job is not None:
                    command = action + " " + _remote_job(job)
                text = _operation(connect, "dashboard")(command)
                if type(text) is not str:
                    raise ValueError(
                        "Unexpected dashboard response. Inspect the job before retrying."
                    )
                print("".join(c if c.isprintable() or c == "\n" else "�" for c in text))
        except ValueError as exc:
            if keyboard is None:
                raise
            print(exc, file=sys.stderr)
        if keyboard is None:
            return
        command = (
            _prompt(
                "Dashboard command [Enter to refresh, watch ID [OFFSET], q to quit] > ",
                keyboard,
            )
            or "list"
        )
        if command in ("q", "quit"):
            return


def _prompt(message, keyboard):
    # Flush in Python before the blocking read so an interrupt at prompt
    # display can unwind through the extension command's normal exit path.
    while True:
        print(message, end="", flush=True)
        try:
            line = keyboard.readline()
        except UnicodeDecodeError:
            print("Could not read command. Try again.", file=sys.stderr)
            continue
        return line.strip() if line else "q"


def dashboard(queue, *, interval=0.2):
    """Keyboard-operated local view. Never expose payloads on refresh."""
    while True:
        jobs = queue.activity()
        print(" #  Task                State         Attempt  Progress  ID")
        for index, job in enumerate(jobs, 1):
            percent = format_progress(job["fraction"])
            print(
                f"{index:2}  {job['name']:18}  {job['state']:12}  {job['attempt']:7}  {percent:8}  {job['id']}"
            )
        if not sys.stdin.isatty():
            return
        try:
            command = _prompt(
                "Refresh [Enter] | watch N [OFFSET] | logs N | dependencies N | schedule N | cancel N | retry N | resume N | quit [q] > ",
                sys.stdin,
            ).split()
            if command in (["q"], ["quit"]):
                return
            if not command:
                continue
            if command[0] == "watch":
                offset = _watch_offset(command)
                command = command[:2]
            if (
                len(command) != 2
                or command[0]
                not in {
                    "watch",
                    "logs",
                    "cancel",
                    "retry",
                    "resume",
                    "schedule",
                    "dependencies",
                }
                or not 1 <= int(command[1]) <= len(jobs)
            ):
                raise ValueError("Choose a listed row")
            job = jobs[int(command[1]) - 1]["id"]
            if command[0] == "watch":
                _watch(
                    Future(queue, job).follow(offset=offset, interval=interval),
                    sys.stdin,
                )
            elif command[0] == "logs":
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
        except ValueError as error:
            print(error)

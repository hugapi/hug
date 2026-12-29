"""Explicit application-owned access to one queue via ordinary Hug functions."""

import json
import math
import time
from datetime import UTC, datetime

from hug.extensions import check_cancelled

from .queue import Future


def format_progress(fraction: float | None) -> str:
    """Keep a missing report distinct from zero. Reserve 100% for a full report."""
    if fraction is None:
        return "—"
    if fraction == 1:
        return "100%"
    return f"{min(99, round(fraction * 100))}%"


def dashboard_command(command):
    words = command.split()
    if not words or words == ["list"]:
        return "list", None
    if words == ["activity"]:
        return "activity", None
    if len(words) != 2 or words[0] not in {
        "inspect",
        "logs",
        "result",
        "dependencies",
        "schedule",
        "cancel",
        "retry",
        "resume",
    }:
        raise ValueError(
            "Use list, activity or inspect, logs, result, dependencies, schedule, cancel, retry or resume followed by a job ID"
        )
    return tuple(words)


class Controls:
    def __init__(self, queue, *, authorize, project_result=None):
        self.queue = queue
        self.authorize = authorize
        self.project_result = project_result

    def event_lines(self, actor, job, *, offset=0) -> list[str]:
        """Return one bounded batch of the same JSON lines as logs --follow."""
        check = self._event_guard(actor, job)
        events = self.queue._follow(job, offset, 0.2, check, once=True)
        lines = [json.dumps(event, allow_nan=False) for event in events]
        check()
        return lines

    def list(self, actor):
        """Only advertise jobs the caller may both discover and inspect."""
        return [
            job
            for job in self.queue.list()
            if self.authorize(actor, "list", job["id"]) is True
            and self.authorize(actor, "inspect", job["id"]) is True
        ]

    def activity(self, actor):
        """Only show jobs whose identity, status and progress may all be read."""
        return [
            job
            for job in self.queue.activity()
            if all(
                self.authorize(actor, action, job["id"]) is True
                for action in ("list", "inspect", "events")
            )
        ]

    def run(self, actor, job: str) -> bool:
        """Claim only this job on the trusted worker. Never accept code or inputs."""
        if self.authorize(actor, "run", job) is not True:
            raise PermissionError("Task access denied")
        self.queue.get(job)
        return self.queue.run_one({job})

    def request(self, actor, action, job):
        """Supply actor from trusted application context, never a form parameter."""
        if (
            action
            not in {
                "inspect",
                "events",
                "result",
                "cancel",
                "retry",
                "dependencies",
                "schedule",
                "resume",
            }
            or self.authorize(actor, action, job) is not True
        ):
            raise PermissionError("Task access denied")
        row = self.queue.get(job)
        if action == "inspect":
            return {
                key: row[key] for key in ("id", "name", "state", "attempt", "cancelled")
            }
        if action == "dependencies":
            return [
                self.request(actor, "inspect", parent)
                for parent in self.queue.dependencies(job)
                if self.authorize(actor, "inspect", parent) is True
            ]
        if action == "schedule":
            return self.queue.schedule(job)
        if action == "resume":
            self.queue.resume(job)
            return True
        if action == "events":
            return self.queue.events(job)
        if action == "result":
            if self.project_result is None:
                raise PermissionError("No public result projection")
            return self.project_result(actor, Future(self.queue, job).result(0))
        if action == "cancel":
            return self.queue.cancel(job)
        self.queue.retry(job)
        return True

    def dashboard(self, actor, command: str = "list") -> str:
        """Render one authorized command for an ordinary text or form adapter."""
        action, job = dashboard_command(command)
        if action == "list":
            return self._rows(self.list(actor)) or "No visible jobs"
        if action == "activity":
            rows = []
            for row in self.activity(actor):
                progress = format_progress(row["fraction"])
                rows.append(f"{self._rows([row])} · progress {progress}")
            return "\n".join(rows) or "No visible jobs"
        value = self.request(actor, "events" if action == "logs" else action, job)
        if action == "inspect":
            return self._rows([value])
        if action == "dependencies":
            return self._rows(value) or "No visible dependencies"
        if action == "logs":
            lines = []
            for event in value:
                fraction = event["fraction"]
                progress = "" if fraction is None else f" {format_progress(fraction)}"
                stamp = datetime.fromtimestamp(event["stamp"], UTC).isoformat()
                lines.append(f"{stamp} {event['kind']}{progress}")
            return "\n".join(lines)
        if action == "schedule":
            return (
                "Unscheduled"
                if value is None
                else datetime.fromtimestamp(value, UTC).isoformat()
            )
        if action == "result":
            return json.dumps(value, allow_nan=False, ensure_ascii=True)
        if action == "cancel":
            return "Cancellation requested" if value else "No cancellation requested"
        return "Retry queued" if action == "retry" else "Resume queued"

    @staticmethod
    def _rows(jobs):
        return "\n".join(
            f"{job['name']} · {job['state']} · attempt {job['attempt']} · {job['id']}"
            for job in jobs
        )

    def follow(self, actor, job, *, offset=0, interval=0.2):
        """Replay and follow redacted history. Recheck access before each event."""

        return self.queue._follow(job, offset, interval, self._event_guard(actor, job))

    def _event_guard(self, actor, job):
        def check():
            if self.authorize(actor, "events", job) is not True:
                raise PermissionError("Task access denied")

        return check


_EVENT_KINDS = frozenset(
    {
        "queued",
        "running",
        "progress",
        "write_intent",
        "done",
        "failed",
        "cancel_requested",
        "cancelled",
        "blocked",
        "incompatible",
        "uncertain",
        "reconciled",
        "manual_retry",
        "resumed",
        "heartbeat",
    }
)


def _decode_batch(lines, offset):
    """Reject the entire response before exposing any fields to an observer."""
    invalid = "Unexpected task event response"
    if type(lines) is not list or len(lines) > 128:
        raise ValueError(invalid)
    events = []
    for line in lines:
        if type(line) is not str or len(line) > 512:
            raise ValueError(invalid)
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            raise ValueError(invalid) from None
        if type(event) is not dict or event.keys() != {
            "kind",
            "offset",
            "stamp",
            "fraction",
        }:
            raise ValueError(invalid)
        kind = event["kind"]
        fraction = event["fraction"]
        if (
            type(kind) is not str
            or kind not in _EVENT_KINDS
            or type(event["offset"]) is not int
            or type(event["stamp"]) not in (int, float)
            or not 0 <= event["stamp"] < 2**63
            or (
                kind == "progress"
                and (type(fraction) not in (int, float) or not 0 <= fraction <= 1)
            )
            or (kind != "progress" and fraction is not None)
        ):
            raise ValueError(invalid)
        if kind == "heartbeat":
            if len(lines) != 1 or event["offset"] != offset:
                raise ValueError(invalid)
            continue
        offset += 1
        if event["offset"] != offset:
            raise ValueError(invalid)
        events.append(event)
    return events


def follow_service(event_lines, job: str, *, offset: int = 0, interval: float = 0.2):
    """Follow a reviewed service operation. Never retry a failed request."""
    if type(offset) is not int or not 0 <= offset < 2**63:
        raise ValueError("Use a nonnegative event offset")
    if (
        type(interval) not in (int, float)
        or not 0 < interval
        or not math.isfinite(interval)
    ):
        raise ValueError("Use a positive finite poll interval")
    while True:
        check_cancelled()
        lines = event_lines(job, offset)
        check_cancelled()
        batch = _decode_batch(lines, offset)
        if not lines:
            return
        for event in batch:
            check_cancelled()
            offset = event["offset"]
            yield event
        if not batch:
            time.sleep(interval)

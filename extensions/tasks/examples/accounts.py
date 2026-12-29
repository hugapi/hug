"""Loopback exercise only. Replace synthetic identities before using real data."""

import asyncio
from functools import cache
from pathlib import Path

from hug_tasks import Controls, Queue, defer

import hug

__all__ = []

# These are application-owned paths, never request parameters.
_root = Path(__file__).resolve().parent / ".hug-tasks"
_files = {"north": _root / "a" / "jobs.db", "south": _root / "b" / "jobs.db"}
_members = {
    "synthetic-north": ("north", "operator"),
    "synthetic-south": ("south", "operator"),
    "synthetic-observer": ("north", "observer"),
}


def _identity(request):
    member = _members.get(request.authorization)
    if member is None:
        raise PermissionError("Unknown caller")
    return member


@hug.task()
def partition(batch: str, rows: int) -> dict:
    hug.progress(0.5, "private source")
    defer(batch, {"rows": rows})
    return {"rows": rows, "internal": "private result"}


@cache
def _store(account):
    queue = Queue(_files[account], principal=account)
    queue.register(partition)
    return queue


def _controls(member):
    account, _ = member
    queue = _store(account)

    def authorize(actor, action, job):
        if actor != member:
            return False
        return action in {"list", "inspect", "events", "dependencies", "schedule"} or (
            actor[1] == "operator" and action in {"result", "run", "cancel"}
        )

    return Controls(
        queue, authorize=authorize, project_result=lambda actor, value: value["rows"]
    )


@hug.post("/refresh", provide={"_member": _identity})
def refresh(batch: str, rows: int, *, _member) -> str:
    account, role = _member
    if role != "operator":
        raise PermissionError("Operator required")
    return _store(account).submit(partition, batch, rows, idempotency_key=batch).id


@hug.post("/run_job", provide={"_member": _identity})
async def run_job(job: str, *, _member) -> bool:
    try:
        return await asyncio.to_thread(_controls(_member).run, _member, job)
    except LookupError:
        raise PermissionError("Task access denied") from None


@hug.post("/event_lines", provide={"_member": _identity})
def event_lines(job: str, offset: int, *, _member) -> list[str]:
    return _controls(_member).event_lines(_member, job, offset=offset)


@hug.post("/dashboard", provide={"_member": _identity})
def dashboard(command: str, *, _member) -> str:
    # The private queue supplies the visible rows in one snapshot. Only
    # addressed commands need to distinguish a missing ID internally.
    try:
        return _controls(_member).dashboard(_member, command)
    except LookupError:
        raise PermissionError("Task access denied") from None


if __name__ == "__main__":
    for account, path in _files.items():
        try:
            Queue.provision(path, principal=account)
        except FileExistsError:
            Queue(path, principal=account)

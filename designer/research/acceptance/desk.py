"""Test-only roles and in-memory issue records for triage.py."""

import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal

import hug


@dataclass
class _Issue:
    number: int
    title: str
    _owner: str
    _contact: str
    status: str = "open"
    revision: int = 1


_issues: dict[int, _Issue] = {}
_lock = Lock()
_reporters = ("lin", "sam")
_accounts = {
    name: os.environ.get("TRIAGE_TRIAL_" + name.upper(), "")
    for name in (*_reporters, "ada")
}


def _account(request) -> str:
    scheme, _, value = (request.authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not value.isascii():
        raise PermissionError
    matches = [
        name
        for name, token in _accounts.items()
        if token and token.isascii() and secrets.compare_digest(value, token)
    ]
    if len(matches) != 1:
        raise PermissionError
    return matches[0]


def _reporter(name):
    if name not in _reporters:
        raise PermissionError
    return name


def _reviewer(name):
    # A local test operator can withdraw this role without restarting the worker.
    if name != "ada" or Path("review-paused").exists():
        raise PermissionError
    return name


def reporter(request) -> str:
    return _reporter(_account(request))


def reviewer(request) -> str:
    return _reviewer(_account(request))


def submit(
    title: Annotated[str, hug.NonEmpty()],
    contact: Annotated[str, hug.Email()],
    *,
    _actor: str,
) -> str:
    with _lock:
        _reporter(_actor)
        number = len(_issues) + 1
        _issues[number] = _Issue(number, title, _actor, contact)
        return f"Report {number} opened."


def _summary(issue):
    return {
        "number": issue.number,
        "title": issue.title,
        "status": issue.status,
        "revision": issue.revision,
    }


def mine(*, _actor: str):
    with _lock:
        _reporter(_actor)
        return [_summary(issue) for issue in _issues.values() if issue._owner == _actor]


def queue(*, _actor: str):
    with _lock:
        _reviewer(_actor)
        return [_summary(issue) for issue in _issues.values()]


def update(
    number: int,
    revision: int,
    status: Literal["investigating", "resolved"],
    *,
    _actor: str,
) -> str:
    with _lock:
        _reviewer(_actor)
        issue = _issues.get(number)
        if issue is None:
            raise PermissionError
        if issue.revision != revision:
            return "No change. Use the latest revision shown in the queue."
        issue.status = status
        issue.revision += 1
        return f"Report {number} is {status}."

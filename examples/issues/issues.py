"""Disposable, per-user issue lists for a trusted local machine."""

import os
import re
import secrets
from contextlib import contextmanager
from dataclasses import dataclass, replace
from threading import Lock
from typing import Annotated, Literal

import hug

# Only the explicitly authenticated routes below are available.
__all__ = []

_tokens = {
    "ada": os.environ.get("ISSUES_ADA_TOKEN", ""),
    "lin": os.environ.get("ISSUES_LIN_TOKEN", ""),
}
if not all(re.fullmatch("[0-9a-f]{64}", token) for token in _tokens.values()):
    raise RuntimeError(
        "Set ISSUES_ADA_TOKEN and ISSUES_LIN_TOKEN using secrets.token_hex(32)."
    )
if secrets.compare_digest(_tokens["ada"], _tokens["lin"]):
    raise RuntimeError("Give each account a different token.")


def _current_user(request) -> str:
    scheme, _, supplied = (request.authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not supplied.isascii():
        raise PermissionError
    for owner, token in _tokens.items():
        if secrets.compare_digest(supplied, token):
            return owner
    raise PermissionError


@dataclass(frozen=True)
class _Issue:
    issue_id: str
    title: str
    status: str = "open"
    revision: int = 1


@dataclass(frozen=True)
class _Update:
    applied: bool
    issue: _Issue


# In-memory state lasts only until the next worker restart.
_issues: dict[str, dict[str, _Issue]] = {owner: {} for owner in _tokens}
_revoked: set[str] = set()
_lock = Lock()


@contextmanager
def _account(actor: str):
    # A token can be revoked after the provider identifies the caller.
    # Check access and perform the operation under the same lock.
    with _lock:
        if actor in _revoked or actor not in _issues:
            raise PermissionError
        yield _issues[actor]


@hug.get("/issues", provide={"_actor": _current_user})
def list_issues(*, _actor: str) -> list[_Issue]:
    """List your issues in creation order."""
    with _account(_actor) as mine:
        return list(mine.values())


@hug.post("/issues", provide={"_actor": _current_user})
def create_issue(title: Annotated[str, hug.NonEmpty()], *, _actor: str) -> _Issue:
    """Open an issue in your list."""
    with _account(_actor) as mine:
        issue = _Issue(secrets.token_hex(16), title)
        mine[issue.issue_id] = issue
        return issue


@hug.post("/issues/status", provide={"_actor": _current_user})
def update_issue(
    issue_id: str, status: Literal["open", "closed"], revision: int, *, _actor: str
) -> _Update:
    """Apply a change only to the revision you saw. Review the current issue on conflict."""
    with _account(_actor) as mine:
        issue = mine.get(issue_id)
        if issue is None:
            # A foreign ID and an unknown ID have the same response.
            raise PermissionError
        if revision != issue.revision:
            return _Update(False, issue)
        updated = replace(issue, status=status, revision=revision + 1)
        mine[issue_id] = updated
        return _Update(True, updated)


@hug.post("/issues/revoke", provide={"_actor": _current_user})
def revoke(*, _actor: str) -> bool:
    """Disable your own token until this worker stops or reloads."""
    with _account(_actor):
        _revoked.add(_actor)
        return True

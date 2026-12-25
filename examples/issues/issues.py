"""Disposable, per-user issue lists for a trusted local machine."""

import os
import re
import secrets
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


# In-memory state lasts only until the next worker restart.
_issues: dict[str, dict[str, _Issue]] = {owner: {} for owner in _tokens}
_lock = Lock()


@hug.get("/issues", provide={"_actor": _current_user})
def list_issues(*, _actor: str) -> list[_Issue]:
    """List your issues in creation order."""
    with _lock:
        return list(_issues[_actor].values())


@hug.post("/issues", provide={"_actor": _current_user})
def create_issue(title: Annotated[str, hug.NonEmpty()], *, _actor: str) -> _Issue:
    """Open an issue in your list."""
    issue = _Issue(secrets.token_hex(16), title)
    with _lock:
        _issues[_actor][issue.issue_id] = issue
    return issue


@hug.post("/issues/status", provide={"_actor": _current_user})
def update_issue(
    issue_id: str, status: Literal["open", "closed"], *, _actor: str
) -> _Issue:
    """Close or reopen one of your issues."""
    with _lock:
        mine = _issues[_actor]
        if issue_id not in mine:
            # A foreign ID and an unknown ID have the same response.
            raise PermissionError
        mine[issue_id] = replace(mine[issue_id], status=status)
        return mine[issue_id]

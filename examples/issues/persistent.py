"""Opt-in SQLite variant. Initialize a fresh store with research/issue-recovery.py."""

import secrets
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import replace
from typing import Annotated, Literal

from issues import _current_user, _Issue, _Update

import hug

__all__ = []


@contextmanager
def _account(actor: str, *, write=False):
    # Never replace a missing store with an empty one. Check revocation and
    # authorize the operation within the same transaction.
    with closing(sqlite3.connect("file:issues.sqlite3?mode=rw", uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        (app_id,) = db.execute("PRAGMA application_id").fetchone()
        (version,) = db.execute("PRAGMA user_version").fetchone()
        if (app_id, version) != (0x48554749, 1):
            raise RuntimeError("Check the issue store before serving requests.")
        if (
            actor not in ("ada", "lin")
            or db.execute("SELECT 1 FROM revoked WHERE owner = ?", (actor,)).fetchone()
        ):
            raise PermissionError
        yield db


def _insert(db, sql, values):
    if db.execute(sql, values).rowcount != 1:
        raise RuntimeError("Issue record was not saved.")


@hug.get("/issues", provide={"_actor": _current_user})
def list_issues(*, _actor: str) -> list[_Issue]:
    with _account(_actor) as db:
        return [
            _Issue(*row)
            for row in db.execute(
                "SELECT issue_id, title, status, revision FROM current_issues "
                "WHERE owner = ? ORDER BY created",
                (_actor,),
            )
        ]


@hug.post("/issues", provide={"_actor": _current_user})
def create_issue(title: Annotated[str, hug.NonEmpty()], *, _actor: str) -> _Issue:
    with _account(_actor, write=True) as db:
        issue = _Issue(secrets.token_hex(16), title)
        _insert(
            db, "INSERT INTO issues VALUES (?, ?, ?)", (issue.issue_id, _actor, title)
        )
        _insert(
            db,
            "INSERT INTO history(issue_id, revision, status) VALUES (?, 1, 'open')",
            (issue.issue_id,),
        )
        return issue


@hug.post("/issues/status", provide={"_actor": _current_user})
def update_issue(
    issue_id: str, status: Literal["open", "closed"], revision: int, *, _actor: str
) -> _Update:
    with _account(_actor, write=True) as db:
        row = db.execute(
            "SELECT issue_id, title, status, revision FROM current_issues "
            "WHERE owner = ? AND issue_id = ?",
            (_actor, issue_id),
        ).fetchone()
        if row is None:
            raise PermissionError
        current = _Issue(*row)
        if revision != current.revision:
            return _Update(False, current)
        _insert(
            db,
            "INSERT INTO history(issue_id, revision, status) VALUES (?, ?, ?)",
            (issue_id, revision + 1, status),
        )
        return _Update(True, replace(current, revision=revision + 1, status=status))


@hug.post("/issues/revoke", provide={"_actor": _current_user})
def revoke(*, _actor: str) -> bool:
    with _account(_actor, write=True) as db:
        _insert(db, "INSERT INTO revoked(owner) VALUES (?)", (_actor,))
        return True


def open_issue(title: Annotated[str, hug.NonEmpty()], *, _actor: str):
    create_issue(title, _actor=_actor)


def my_issues(*, _actor: str):
    return list_issues(_actor=_actor)[::-1]


def _page_actor(request) -> str:
    # Protect even the page shell. Reads and writes check again in their transactions.
    actor = _current_user(request)
    with _account(actor):
        return actor


@hug.page("/", provide={"_actor": _page_actor})
def tracker(*, _actor: str):
    composer = hug.form(
        open_issue,
        button="Open issue",
        clear_on_success=["title"],
        focus_on_success="title",
    )
    return hug.column(
        hug.heading("Issue tracker"),
        composer,
        hug.table(
            my_issues,
            columns=["title", "status", "revision"],
            page_size=5,
            refresh_on=composer.success,
        ),
    )

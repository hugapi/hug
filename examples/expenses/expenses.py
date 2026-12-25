"""A local USD expense ledger. Only the four registered commands are exposed."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass

import hug

__all__ = ["approve", "recent", "submit", "totals"]

MANAGER_LIMIT_CENTS = 50_000
ACCOUNT_LIMIT_CENTS = 2**63 - 1  # Keep every possible subtotal a signed 64-bit integer.


@dataclass(frozen=True)
class Actor:
    id: str
    team: str
    role: str


# A trusted operator selects a fictional account for this local demonstration.
ACCOUNTS = {
    "alex": Actor("alex", "studio", "employee"),
    "jo": Actor("jo", "studio", "employee"),
    "max": Actor("max", "studio", "manager"),
    "lee": Actor("lee", "studio", "finance"),
    "pat": Actor("pat", "warehouse", "finance"),
}


def _actor() -> Actor:
    actor = ACCOUNTS.get(os.environ.get("EXPENSES_ACTOR", ""))
    if actor is None:
        raise PermissionError("Set EXPENSES_ACTOR to a known local demo account.")
    return actor


def may_approve(actor: Actor, expense: sqlite3.Row) -> bool:
    if actor.team != expense["team"] or actor.id == expense["submitted_by"]:
        return False
    if expense["approved_by"] is not None:
        return False
    return actor.role == "finance" or (
        actor.role == "manager" and expense["amount_cents"] <= MANAGER_LIMIT_CENTS
    )


@contextmanager
def _ledger() -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect("expenses.sqlite3")) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY,
                team TEXT NOT NULL,
                submitted_by TEXT NOT NULL,
                purpose TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
                approved_by TEXT CHECK (approved_by <> submitted_by)
            )
        """)
        yield db


def _totals(db: sqlite3.Connection, actor: Actor) -> dict[str, int]:
    # Python integers can sum older ledgers that overflow SQLite's SUM.
    totals = {"pending": 0, "approved": 0}
    rows = db.execute(
        "SELECT amount_cents, approved_by FROM expenses WHERE team = ? AND submitted_by = ?",
        (actor.team, actor.id),
    )
    for amount, approver in rows:
        totals["pending" if approver is None else "approved"] += amount
    if sum(totals.values()) > ACCOUNT_LIMIT_CENTS:
        raise ValueError(
            f"Existing expenses exceed the account limit of {ACCOUNT_LIMIT_CENTS} cents. "
            "Use recent to review the ledger."
        )
    return totals


@hug.cli()
def submit(purpose: str, amount_cents: int) -> int:
    """Record a pending USD expense and return its ID."""
    actor = _actor()
    if not purpose.strip():
        raise ValueError("Describe the expense.")
    if type(amount_cents) is not int or amount_cents < 0:
        raise ValueError("Enter a nonnegative amount in whole USD cents.")
    with _ledger() as db:
        # Concurrent submissions must check the balance under the same write lock.
        db.execute("BEGIN IMMEDIATE")
        if sum(_totals(db, actor).values()) + amount_cents > ACCOUNT_LIMIT_CENTS:
            raise ValueError(
                f"This expense would exceed the account limit of {ACCOUNT_LIMIT_CENTS} cents."
            )
        row = db.execute(
            "INSERT INTO expenses (team, submitted_by, purpose, amount_cents) VALUES (?, ?, ?, ?)",
            (actor.team, actor.id, purpose.strip(), amount_cents),
        )
        if row.rowcount != 1 or row.lastrowid is None:
            raise RuntimeError("Expense was not recorded.")
        return row.lastrowid


@hug.cli()
def recent(before: int = 0) -> list[dict]:
    """List up to 20 visible expenses. Use --before ID to see older entries."""
    actor = _actor()
    can_read_team = actor.role in {"manager", "finance"}
    with _ledger() as db:
        rows = db.execute(
            """
            SELECT * FROM expenses
            WHERE team = ? AND (submitted_by = ? OR ?)
              AND (? = 0 OR id < ?)
            ORDER BY id DESC LIMIT 20
            """,
            (actor.team, actor.id, can_read_team, before, before),
        )
        return [
            {
                "id": row["id"],
                "purpose": row["purpose"],
                "amount_cents": row["amount_cents"],
                "submitted_by": row["submitted_by"],
                "status": "pending" if row["approved_by"] is None else "approved",
                "approved_by": row["approved_by"],
                "actions": ["Approve"] if may_approve(actor, row) else [],
            }
            for row in rows
        ]


@hug.cli()
def totals() -> dict[str, int]:
    """Total your own pending and approved expenses in USD cents."""
    actor = _actor()
    with _ledger() as db:
        return _totals(db, actor)


@hug.cli()
def approve(expense_id: int) -> str:
    """Approve a pending expense if the current account is eligible."""
    actor = _actor()
    with _ledger() as db:
        # Take the write lock before reading. A stale list grants no authority.
        db.execute("BEGIN IMMEDIATE")
        expense = db.execute(
            "SELECT * FROM expenses WHERE team = ? AND id = ?",
            (actor.team, expense_id),
        ).fetchone()
        if expense is None or not may_approve(actor, expense):
            raise PermissionError("Approval denied.")
        update = db.execute(
            "UPDATE expenses SET approved_by = ? WHERE team = ? AND id = ?",
            (actor.id, actor.team, expense_id),
        )
        if update.rowcount != 1:
            raise RuntimeError("Approval was not recorded.")
    return "Approved"

"""Personal filing desk. Copy beside the trusted local expenses.py example."""

from collections import Counter
from contextlib import contextmanager
from typing import Literal

import expenses
import hug


def record(purpose: str, amount_cents: int) -> str:
    """Submit a new expense using whole USD cents."""
    number = expenses.submit(purpose, amount_cents)
    return f"Expense {number} recorded. Choose a category below."


def my_recent():
    """Show my twenty newest expenses, including any approvals."""
    owner = expenses._actor()
    with expenses._ledger() as db:
        return [
            dict(row)
            for row in db.execute(
                """
                SELECT id, purpose, amount_cents,
                       CASE WHEN approved_by IS NULL THEN 'Pending' ELSE 'Approved' END AS status
                FROM expenses WHERE team = ? AND submitted_by = ?
                ORDER BY id DESC LIMIT 20
                """,
                (owner.team, owner.id),
            )
        ]


@contextmanager
def _filing():
    owner = expenses._actor()
    with expenses._ledger() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS filing (
                expense_id INTEGER PRIMARY KEY REFERENCES expenses(id),
                category TEXT NOT NULL CHECK (category IN ('Travel', 'Meals', 'Supplies'))
            )
        """)
        yield db, owner


def categorize(
    expense_id: int, category: Literal["Travel", "Meals", "Supplies"]
) -> str:
    """File your own expense. Choosing another category replaces the old one."""
    with _filing() as (db, owner):
        changed = db.execute(
            """
            INSERT INTO filing (expense_id, category)
            SELECT id, ? FROM expenses WHERE id = ? AND team = ? AND submitted_by = ?
            ON CONFLICT(expense_id) DO UPDATE SET category = excluded.category
            """,
            (category, expense_id, owner.team, owner.id),
        )
        if not changed.rowcount:
            raise PermissionError
    return f"Expense {expense_id} filed under {category}. Run a new summary to see the change."


def summary(status: Literal["All", "Pending", "Approved"] = "All") -> str:
    """Total all your expenses matching the selected status, including older rows."""
    totals = Counter()
    with _filing() as (db, owner):
        for row in db.execute(
            """
            SELECT coalesce(f.category, 'Unfiled') AS category, e.amount_cents, e.approved_by
            FROM expenses e LEFT JOIN filing f ON f.expense_id = e.id
            WHERE e.team = ? AND e.submitted_by = ?
            """,
            (owner.team, owner.id),
        ):
            state = "Pending" if row["approved_by"] is None else "Approved"
            if status in ("All", state):
                totals[row["category"]] += row["amount_cents"]
    rows = [
        f"{category}  {amount:,} cents" for category, amount in sorted(totals.items())
    ]
    return "\n".join([f"{status} expenses · {sum(totals.values()):,} cents", *rows])


@hug.page("/")
def personal():
    entry = hug.form(
        record,
        button="Record expense",
        clear_on_success=["purpose", "amount_cents"],
        focus_on_success="purpose",
    )
    return hug.column(
        hug.heading("My expense notebook"),
        hug.text("Amounts are in USD cents. Record an expense, then file it by ID."),
        entry,
        hug.table(
            my_recent,
            columns=["id", "purpose", "amount_cents", "status"],
            page_size=10,
            refresh_on=entry.success,
        ),
        hug.heading("File an expense", level=2),
        hug.form(categorize, button="Set category", clear_on_success=["expense_id"]),
        hug.heading("Spending by category", level=2),
        hug.text(
            "Refresh the list after approval. Run a new summary after each change."
        ),
        hug.form(summary, button="Show summary"),
    )

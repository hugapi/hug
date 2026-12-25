"""Local studio expenses. Copy examples/expenses/expenses.py beside this as ledger.py."""

from collections import Counter
from typing import Annotated, Literal

import hug
import ledger


def account(request) -> str:
    """Every client of this local worker shares the operator's demo account."""
    return ledger._actor().id


def reviewer(request) -> str:
    """Limit the approval page to the current team's managers and finance staff."""
    return _reviewer(account(request)).id


def _owner(name):
    actor = ledger._actor()
    if actor.id != name:
        raise PermissionError
    return actor


def _reviewer(name):
    actor = _owner(name)
    if actor.role not in {"manager", "finance"}:
        raise PermissionError
    return actor


def record(
    purpose: Annotated[str, hug.NonEmpty()], amount_cents: int, *, _actor: str
) -> str:
    """Record whole USD cents. File the new expense by number below."""
    _owner(_actor)
    if not purpose.strip():
        raise hug.InputError("purpose", "Describe the expense.")
    if not 0 <= amount_cents <= ledger.ACCOUNT_LIMIT_CENTS:
        raise hug.InputError(
            "amount_cents",
            "Enter a nonnegative amount in whole USD cents within the account limit.",
        )
    number = ledger.submit(purpose, amount_cents)
    return f"Recorded expense {number}. Choose a category below."


def mine(*, _actor: str):
    """My twenty newest expenses. Request a report to see categories and totals."""
    owner = _owner(_actor)
    with ledger._ledger() as db:
        return [
            dict(row)
            for row in db.execute(
                """SELECT id, purpose, amount_cents,
                          CASE WHEN approved_by IS NULL THEN 'Pending' ELSE 'Approved' END AS status
                   FROM expenses WHERE team = ? AND submitted_by = ?
                   ORDER BY id DESC LIMIT 20""",
                (owner.team, owner.id),
            )
        ]


def _filing_table(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS filing (
            expense_id INTEGER PRIMARY KEY REFERENCES expenses(id),
            category TEXT NOT NULL CHECK (category IN ('Meals', 'Supplies', 'Travel'))
        )
    """)


def categorize(
    expense_id: int,
    category: Literal["Meals", "Supplies", "Travel"],
    *,
    _actor: str,
) -> str:
    """Set or replace a private category on one of your expenses."""
    owner = _owner(_actor)
    with ledger._ledger() as db:
        _filing_table(db)
        changed = db.execute(
            """INSERT INTO filing (expense_id, category)
               SELECT id, ? FROM expenses WHERE id = ? AND team = ? AND submitted_by = ?
               ON CONFLICT(expense_id) DO UPDATE SET category = excluded.category""",
            (category, expense_id, owner.team, owner.id),
        )
        if not changed.rowcount:
            raise PermissionError
    return f"Filed expense {expense_id} under {category}. Request a new report."


def _money(amount):
    return "1 cent" if amount == 1 else f"{amount:,} cents"


def report(
    status: Literal["All", "Pending", "Approved"] = "All",
    category: Literal["All", "Meals", "Supplies", "Travel", "Unfiled"] = "All",
    *,
    _actor: str,
) -> str:
    """Total all matching expenses and show the twenty newest matches."""
    owner = _owner(_actor)
    totals = Counter()
    details = []
    count = 0
    with ledger._ledger() as db:
        _filing_table(db)
        for row in db.execute(
            """SELECT e.id, e.purpose, e.amount_cents,
                      CASE WHEN e.approved_by IS NULL THEN 'Pending' ELSE 'Approved' END AS status,
                      coalesce(f.category,'Unfiled') AS category
               FROM expenses e LEFT JOIN filing f ON e.id = f.expense_id
               WHERE e.team = ? AND e.submitted_by = ? ORDER BY e.id DESC""",
            (owner.team, owner.id),
        ):
            if status not in ("All", row["status"]) or category not in (
                "All",
                row["category"],
            ):
                continue
            count += 1
            totals[row["category"]] += row["amount_cents"]
            if count <= 20:
                details.append(
                    f"#{row['id']} {row['status']} · {row['category']} · "
                    f"{_money(row['amount_cents'])} · {row['purpose']}"
                )
    return "\n".join(
        [
            f"Status {status} · Category {category} · {_money(sum(totals.values()))}",
            *(f"{key}  {_money(amount)}" for key, amount in sorted(totals.items())),
            f"Showing {len(details)} of {count}",
            *details,
        ]
    )


def eligible(*, _actor: str):
    """Show expenses that this reviewer can approve, excluding personal categories."""
    actor = _reviewer(_actor)
    with ledger._ledger() as db:
        return [
            {key: row[key] for key in ("id", "purpose", "amount_cents", "submitted_by")}
            for row in db.execute(
                """SELECT * FROM expenses WHERE team = ? AND approved_by IS NULL
                   ORDER BY id DESC""",
                (actor.team,),
            )
            if ledger.may_approve(actor, row)
        ]


def authorize(expense_id: int, *, _actor: str) -> str:
    """Recheck the current expense under the ledger's write lock."""
    _reviewer(_actor)
    return ledger.approve(expense_id)

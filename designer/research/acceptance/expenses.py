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
    try:
        number = ledger.submit(purpose, amount_cents)
    except ValueError as error:
        # The CLI uses ValueError for both a new charge over the limit and
        # an already inconsistent ledger. Only the first is a field error.
        limit = f"This expense would exceed the account limit of {ledger.ACCOUNT_LIMIT_CENTS} cents."
        if error.args != (limit,):
            raise
        raise hug.InputError(
            "amount_cents",
            "This expense would exceed your account limit. Check your totals before filing.",
        ) from error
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


def _filing_table(db, *, writing=False):
    def current():
        return any(
            col["name"] == "revision" for col in db.execute("PRAGMA table_info(filing)")
        )

    if not writing and current():
        return
    # A report and a first filing can both discover a legacy ledger.
    # Recheck under the same lock used for category changes.
    db.execute("BEGIN IMMEDIATE")
    if current():
        return
    db.execute("""
        CREATE TABLE IF NOT EXISTS filing (
            expense_id INTEGER PRIMARY KEY REFERENCES expenses(id),
            category TEXT NOT NULL CHECK (category IN ('Meals', 'Supplies', 'Travel'))
        )
    """)
    # Each existing row already represents a filing. Unfiled expenses have no row.
    db.execute("""
        ALTER TABLE filing ADD COLUMN revision INTEGER NOT NULL DEFAULT 1
        CHECK (typeof(revision) = 'integer' AND revision > 0)
    """)


def categorize(
    expense_id: int,
    category: Literal["Meals", "Supplies", "Travel"],
    filing_revision: int = 0,
    *,
    _actor: str,
) -> str:
    """Use revision 0 for a first filing. To refile, use the revision from Show report."""
    owner = _owner(_actor)
    with ledger._ledger() as db:
        _filing_table(db, writing=True)
        current = db.execute(
            """SELECT coalesce(f.revision, 0)
               FROM expenses e LEFT JOIN filing f ON e.id = f.expense_id
               WHERE e.id = ? AND e.team = ? AND e.submitted_by = ?""",
            (expense_id, owner.team, owner.id),
        ).fetchone()
        if current is None:
            raise PermissionError
        if filing_revision < 0:
            raise hug.InputError("filing_revision", "Use revision 0 or higher.")
        if filing_revision != current[0]:
            raise hug.InputError(
                "filing_revision",
                "Filing changed. Choose Show report and check the latest revision before trying again.",
            )
        db.execute(
            """INSERT INTO filing (expense_id, category) VALUES (?, ?)
               ON CONFLICT(expense_id) DO UPDATE
               SET category = excluded.category, revision = filing.revision + 1""",
            (expense_id, category),
        )
    return f"Filed expense {expense_id} under {category}. Filing revision {filing_revision + 1}."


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
                      coalesce(f.category,'Unfiled') AS category,
                      coalesce(f.revision, 0) AS revision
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
                    f"Filing revision {row['revision']} · {_money(row['amount_cents'])} · {row['purpose']}"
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

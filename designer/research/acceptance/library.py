"""Three shared tools. Two desks. One local ledger of fictional paper slips."""

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import Literal, get_args

import hug

Tool = Literal["Bike pump", "Fruit picker", "Tile cutter"]


@dataclass(frozen=True)
class Shelf:
    tool: str
    status: str


@contextmanager
def _ledger():
    with closing(sqlite3.connect("loans.sqlite3")) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS loans (
                slip INTEGER PRIMARY KEY,
                tool TEXT NOT NULL,
                returned INTEGER NOT NULL DEFAULT 0
            )
        """)
        db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS out ON loans(tool) WHERE returned = 0"
        )
        yield db


def _check(tool, slip):
    if tool not in get_args(Tool) or type(slip) is not int or not 1 <= slip <= 999999:
        raise PermissionError


def lend(tool: Tool, slip: int) -> str:
    """Use a fresh slip from 1 to 999999. Check the shelf before lending."""
    _check(tool, slip)
    with _ledger() as db:
        changed = db.execute(
            "INSERT INTO loans (tool, slip) VALUES (?, ?) ON CONFLICT DO NOTHING",
            (tool, slip),
        )
        if not changed.rowcount:
            raise PermissionError
    return f"{tool} checked out."


def receive(tool: Tool, slip: int) -> str:
    """Match the tool to the slip issued at checkout."""
    _check(tool, slip)
    with _ledger() as db:
        changed = db.execute(
            "UPDATE loans SET returned = 1 WHERE tool = ? AND slip = ? AND returned = 0",
            (tool, slip),
        )
        if not changed.rowcount:
            raise PermissionError
    return f"{tool} back on the shelf."


def shelf() -> list[Shelf]:
    """Show the three tools without exposing the slip ledger."""
    with _ledger() as db:
        out = {
            row[0] for row in db.execute("SELECT tool FROM loans WHERE returned = 0")
        }
    return [
        Shelf(name, "On loan" if name in out else "Available")
        for name in get_args(Tool)
    ]


@hug.page("/")
def checkout():
    loan = hug.form(
        lend,
        button="Lend tool",
        clear_on_success=["slip"],
        focus_on_success="slip",
    )
    return hug.column(
        hug.heading("Maple Street tool library"),
        hug.text("Use a new slip from 1 to 999,999. Record returns at /returns."),
        hug.row(
            loan,
            hug.table(
                shelf,
                columns=["tool", "status"],
                page_size=3,
                refresh_on=loan.success,
                refresh_every=30,
            ),
        ),
        hug.text("If lending is blocked, reload and check the shelf and slip number."),
    )


def _desk_note(title, instructions):
    return hug.column(hug.heading(title, level=2), hug.text(instructions))


@hug.page("/returns")
def returns():
    handoff = hug.form(
        receive,
        button="Record return",
        clear_on_success=["slip"],
        focus_on_success="slip",
    )
    return hug.column(
        hug.heading("Returns desk"),
        hug.row(
            _desk_note(
                "Slip in hand",
                "Check the number and the tool before recording a return.",
            ),
            _desk_note(
                "Missing slip",
                "Set the tool aside for the desk lead. Leave the loan open.",
            ),
        ),
        handoff,
        hug.table(
            shelf,
            columns=["tool", "status"],
            page_size=3,
            refresh_on=handoff.success,
            refresh_every=30,
        ),
    )

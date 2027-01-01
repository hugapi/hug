"""A local bakery counter. Order up to twelve bags of rolls at a time."""

import sqlite3
from contextlib import closing
from pathlib import Path

import hug
from hug import ui

DATABASE = Path(__file__).resolve().with_name("orders.sqlite3")


def order(bags: int):
    if not 1 <= bags <= 12:
        raise hug.InputError("bags", "Choose 1 to 12 bags.")
    with closing(sqlite3.connect(DATABASE)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS orders (bags INTEGER NOT NULL)")
        db.execute("INSERT INTO orders VALUES (?)", (bags,))


def refresh():
    """Explicitly request fresh figures without placing an order."""


def total(source):
    if not DATABASE.exists():
        return "No orders"
    with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)) as db:
        bags = db.execute("SELECT sum(bags) FROM orders").fetchone()[0]
    return f"Total bags: {bags}"


def recent(source):
    if not DATABASE.exists():
        return "No orders"
    with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT bags FROM orders ORDER BY rowid DESC LIMIT 3")
        return "Latest orders: " + ", ".join(str(row[0]) for row in rows)


@ui.page("/", state=dict, fallback="Open the bakery counter with hug ui app.py.")
def counter(state):
    return ui.column(
        hug.form(order, button="Place order", clear_on_success=["bags"]),
        ui.button("Refresh", refresh, key="refresh", shortcuts=("F5",)),
        ui.display(
            "Total bags", key="total", refresh_on=("order", "refresh"), read=total
        ),
        ui.display(
            "Latest orders", key="recent", refresh_on=("order", "refresh"), read=recent
        ),
        style=ui.Style(gap=12, padding=16, width=400),
    )

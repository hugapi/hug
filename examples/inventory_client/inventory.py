"""A small local inventory. Use a shared database across real workers."""

import sqlite3
from contextlib import closing
from pathlib import Path

__all__ = ["get_product", "reserve"]


def _database():
    db = sqlite3.connect(Path(__file__).with_name("inventory.sqlite3"))
    db.execute(
        "CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, units INTEGER)"
    )
    db.execute("INSERT OR IGNORE INTO products VALUES (42, 12)")
    db.commit()
    return db


def get_product(product: int) -> int:
    """Return the number of units available."""
    with closing(_database()) as db:
        row = db.execute("SELECT units FROM products WHERE id=?", (product,)).fetchone()
        return row[0] if row else 0


def reserve(product: int, *, quantity: int = 1) -> bool:
    """Reserve positive quantities while stock lasts."""
    if quantity <= 0:
        return False
    with closing(_database()) as db, db:
        return (
            db.execute(
                "UPDATE products SET units=units-? WHERE id=? AND units>=?",
                (quantity, product, quantity),
            ).rowcount
            == 1
        )

"""Fictional settlement service. No payment or messaging SDKs."""

import sqlite3
from contextlib import closing
from pathlib import Path

__all__ = ["charge", "deliver"]


def _append(kind, detail):
    with closing(sqlite3.connect(Path(__file__).with_name("demo.sqlite3"))) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS journal(kind TEXT, detail TEXT)")
        return db.execute("INSERT INTO journal VALUES (?, ?)", (kind, detail)).lastrowid


def charge(cents: int) -> str:
    return f"demo-{_append('charge', cents)}"


def deliver(receipt: str) -> bool:
    return bool(_append("outbox", receipt))

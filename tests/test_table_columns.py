"""Observe table configuration diagnostics outside the installed worker."""

import tempfile
import unittest
from pathlib import Path

from test_runtime import request, server

APP = """
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import sys
import hug

# Capture the worker's Python diagnostics separately from browser responses.
sys.stderr = open("worker.log", "w", encoding="utf-8", buffering=1)

@dataclass
class Post:
    text: str
    _secret_marker: str

def posts() -> list[Post]:
    return []

def recent(cursor, limit) -> hug.Page[Post]:
    if Path("revoked").exists():
        raise PermissionError
    return hug.Page([])

def mixed():
    return [
        {"text": "first-value", "message": "second-value"},
        {"text": "third-value", "untrusted_marker": "hidden-value"},
    ]

@hug.page("/")
def home():
    return hug.column(
        hug.table(posts, key="valid", columns=["text"]),
        hug.table(posts, key="typo", columns=["message"]),
        hug.table(recent, columns=["text", "created"]),
        hug.table(mixed, key="mixed", columns=["message"]),
        hug.table(mixed, key="correct", columns=["text"]),
    )
"""


class TableColumns(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "app.py").write_text(APP)
        self.host = self.enterContext(server(self.root, "app.py", dev=True))
        self.log = self.root / "worker.log"

    def table(self, name):
        status, _, body = request(self.host, **{"X-Hug-Table": name})
        self.assertEqual(status, 200, body)
        return body

    def failure(self, name):
        body = self.table(name)
        self.assertIn("Could not load this table.", body)
        self.assertIn("Retry", body)
        self.assertNotIn("columns[", body)
        self.assertNotIn("Declared public fields", body)
        return body

    def test_declared_rows_even_without_items(self):
        self.assertIn("No entries yet.", self.table("valid"))
        self.failure("typo")
        self.failure("recent")
        diagnostic = self.log.read_text()
        self.assertIn("columns[0] ('message')", diagnostic)
        self.assertIn("columns[1] ('created')", diagnostic)
        self.assertIn("Declared public fields: text", diagnostic)
        self.assertNotIn("_secret_marker", diagnostic)
        self.assertIn("No entries yet.", self.table("valid"))

    def test_all_projected_rows_checked_without_disclosure(self):
        body = self.failure("mixed")
        diagnostic = self.log.read_text()
        self.assertIn("columns[0] ('message')", diagnostic)
        self.assertIn("present in every row", diagnostic)
        for value in (
            "first-value",
            "second-value",
            "third-value",
            "hidden-value",
            "untrusted_marker",
        ):
            self.assertNotIn(value, diagnostic + body)
        self.assertIn("third-value", self.table("correct"))

    def test_access_denial_takes_precedence(self):
        (self.root / "revoked").touch()
        status, _, _ = request(self.host, **{"X-Hug-Table": "recent"})
        self.assertEqual(status, 403)
        self.assertNotIn("columns[", self.log.read_text())

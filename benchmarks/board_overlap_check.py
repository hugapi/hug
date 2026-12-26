"""Check board visibility at controlled SQLite transaction boundaries."""

import json
import re
import sqlite3
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import test_board
from test_runtime import request, server

# Only the disposable board worker uses this connection factory. The first
# insert creates a committed baseline. Hold the next two inside their actual
# transactions, without changing the SQL, locking policy or commit operation.
PROBE = """
import sqlite3
import time
from functools import partial
from pathlib import Path

class _Observed(sqlite3.Connection):
    def execute(self, sql, *args):
        if sql == "BEGIN IMMEDIATE" and Path("inserted-2").exists():
            self.set_trace_callback(_enter)
        row = super().execute(sql, *args)
        if sql.startswith("INSERT INTO hug_records") and row.lastrowid in (2, 3):
            if not self.in_transaction:
                raise RuntimeError("Insert outside transaction")
            Path(f"inserted-{row.lastrowid}").touch()
            deadline = time.monotonic() + 6
            while not Path(f"release-{row.lastrowid}").exists():
                if time.monotonic() > deadline:
                    raise TimeoutError("Commit gate timed out")
                time.sleep(0.005)
        return row

def _enter(statement):
    if statement == "BEGIN IMMEDIATE":
        Path("competing").touch()

sqlite3.connect = partial(sqlite3.connect, factory=_Observed)
"""


class BoardOverlap(unittest.TestCase):
    def wait_for(self, marker, writer):
        deadline = time.monotonic() + 4
        while not (self.root / marker).exists():
            if writer.done():
                self.fail(f"Writer returned {writer.result()} before {marker}")
            if time.monotonic() > deadline:
                self.fail(f"Missing transaction marker {marker}")
            time.sleep(0.005)

    def snapshot(self, host, *expected):
        for headers in ({}, {"X-Hug-Table": "recent_posts"}):
            status, _, page = request(host, **headers)
            self.assertEqual(status, 200)
            self.assertEqual(page.count("@writers.example.org"), 0)
            self.assertEqual(re.findall(r"board-ticket-([123])", page), list(expected))

    def test_reader_sees_only_committed_posts_while_writers_overlap(self):
        test_board.Board.setUp(self)
        original = self.script.read_text(encoding="utf-8")
        self.script.write_text(original + PROBE, encoding="utf-8")
        with server(self.root, "board.py", dev=True) as host:
            sessions = {i: test_board.Board.load(self, host) for i in (1, 2, 3)}

            def post(i):
                cookie, form = sessions[i]
                fields = {
                    "email": f"author{i}@writers.example.org",
                    "text": f"board-ticket-{i}",
                }
                return request(host, form | fields, Cookie=cookie)[0]

            self.assertEqual(post(1), 303)
            with ThreadPoolExecutor(max_workers=2) as clients:
                try:
                    first = clients.submit(post, 2)
                    self.wait_for("inserted-2", first)
                    second = clients.submit(post, 3)
                    self.wait_for("competing", second)
                    self.snapshot(host, "1")
                    self.assertFalse(first.done() or second.done())
                    (self.root / "release-2").touch()
                    self.assertEqual(first.result(), 303)
                    self.wait_for("inserted-3", second)
                    self.snapshot(host, "2", "1")
                    self.assertFalse(second.done())
                finally:
                    for i in (2, 3):
                        (self.root / f"release-{i}").touch()
                self.assertEqual(second.result(), 303)
            self.snapshot(host, "3", "2", "1")
            for i, (cookie, _) in sessions.items():
                status, _, receipt = request(host, Cookie=cookie)
                self.assertEqual(status, 200)
                self.assertEqual(receipt.partition("<script")[0].count("Saved."), 1)
                self.assertEqual(receipt.count("@writers.example.org"), 1)
                self.assertEqual(receipt.count(f"author{i}@writers.example.org"), 1)

        db = (self.root / "board.sqlite3").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(db, uri=True)) as connection:
            rows = connection.execute("SELECT payload FROM hug_records ORDER BY id")
            posts = [json.loads(payload) for (payload,) in rows]
            self.assertEqual(
                [(post["_email"], post["text"]) for post in posts],
                [
                    (f"author{i}@writers.example.org", f"board-ticket-{i}")
                    for i in (1, 2, 3)
                ],
            )
        self.script.write_text(original, encoding="utf-8")
        with server(self.root, "board.py", dev=True) as host:
            self.snapshot(host, "3", "2", "1")


if __name__ == "__main__":
    unittest.main()

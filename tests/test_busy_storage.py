"""A refused operation must be able to respond while the store is locked."""

import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from test_runtime import request, server

APP = """
from contextlib import closing
from pathlib import Path
import sqlite3
import hug

def save(title: str):
    with closing(sqlite3.connect("library.db", timeout=0)) as db:
        try:
            db.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode == sqlite3.SQLITE_BUSY:
                raise hug.Busy() from None
            raise
        db.execute("INSERT INTO books VALUES (?)", (title,))
        db.commit()

def shelf():
    with Path("reads").open("a") as audit:
        print("read", file=audit)
    with closing(sqlite3.connect("library.db", timeout=0)) as db:
        return [{"title": row[0]} for row in db.execute("SELECT title FROM books")]

@hug.page("/")
def home():
    add = hug.form(save)
    return hug.column(add, hug.table(shelf, columns=["title"], refresh_on=add.success))
"""


class BusyStorage(unittest.TestCase):
    def test_reply_before_unlock_then_one_deliberate_write(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "app.py").write_text(APP)
        database = root / "library.db"
        with closing(sqlite3.connect(database)) as lock:
            lock.execute("PRAGMA journal_mode=DELETE")
            lock.execute("CREATE TABLE books(title TEXT NOT NULL)")
            with server(root, "app.py", dev=True) as host:
                status, cookie, page = request(host)
                self.assertEqual(status, 200)
                headers = {"Cookie": cookie.split(";")[0]}
                form = dict(
                    re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', page)
                )
                draft = form | {"title": "Atlas"}
                lock.execute("BEGIN EXCLUSIVE")
                status, _, page = request(host, draft, **headers)
                self.assertTrue(lock.in_transaction)
                self.assertEqual(status, 503)
                self.assertIn('value="Atlas"', page)
                self.assertNotIn('aria-invalid="true"', page)
                self.assertEqual((root / "reads").read_text().splitlines(), ["read"])
                self.assertEqual(lock.execute("SELECT * FROM books").fetchall(), [])
                lock.rollback()
                self.assertEqual(request(host, draft, **headers)[0], 303)
                self.assertEqual(request(host, **headers)[0], 200)
        with closing(sqlite3.connect(database)) as reopened:
            self.assertEqual(
                reopened.execute("SELECT * FROM books").fetchall(), [("Atlas",)]
            )

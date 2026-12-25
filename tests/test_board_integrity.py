"""The installed board must never report a failed SQLite append as a save."""

import sqlite3
import unittest
from contextlib import closing

import test_board
from test_runtime import request, server

FIRST = {"email": "private@example.org", "text": "Stored once"}
DRAFT = {"email": "writer@example.org", "text": "New draft"}
BLOCK = """CREATE TRIGGER block_post BEFORE INSERT ON hug_records
BEGIN SELECT RAISE(IGNORE); END"""


class BoardIntegrity(unittest.TestCase):
    def setUp(self):
        test_board.Board.setUp(self)
        self.path = self.root / "board.sqlite3"
        self.errors = self.root / "errors"
        self.host = self.enterContext(
            server(self.root, "board.py", dev=True, stderr_path=self.errors)
        )
        cookie, form = test_board.Board.load(self, self.host)
        status, _, _ = request(self.host, form | FIRST, Cookie=cookie)
        self.assertEqual(status, 303)
        self.cookie, self.form = test_board.Board.load(self, self.host)

    def execute(self, sql, args=()):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(sql, args).fetchall()

    def submit(self):
        status, _, page = request(self.host, self.form | DRAFT, Cookie=self.cookie)
        self.assertEqual(status, 500)
        self.assertIn("Check the outcome before submitting again", page)
        self.assertIn('value="New draft"', page)
        self.assertNotIn("Saved.", page.split("<script", 1)[0])
        self.assertNotIn(FIRST["email"], page)
        self.assertNotIn("hug_records", page)
        return page

    def test_lost_definition_neither_rebinds_old_rows_nor_confirms_a_save(self):
        self.execute("DELETE FROM hug_collections WHERE name='posts'")
        before = self.path.read_bytes()
        page = self.submit()
        self.assertNotIn(FIRST["text"], page)
        self.assertIn("Could not load this table", page)
        self.assertEqual(self.path.read_bytes(), before)
        report = self.errors.read_text(encoding="utf-8")
        self.assertIn("Collection storage is incomplete", report)
        self.assertNotIn(FIRST["email"], report)

    def test_duplicate_stored_key_never_reaches_the_public_table(self):
        [(payload,)] = self.execute("SELECT payload FROM hug_records")
        self.execute(
            "UPDATE hug_records SET payload=?",
            ('{"text":"wrong value",' + payload[1:],),
        )
        status, _, table = request(
            self.host, Cookie=self.cookie, **{"X-Hug-Table": "recent_posts"}
        )
        self.assertEqual(status, 200)
        self.assertIn("Could not load this table", table)
        for hidden in ("wrong value", FIRST["email"], FIRST["text"]):
            self.assertNotIn(hidden, table)
            self.assertNotIn(hidden, self.errors.read_text(encoding="utf-8"))

    def test_ignored_insert_leaves_previous_post_visible_and_draft_uncommitted(self):
        self.execute(BLOCK)
        page = self.submit()
        self.assertIn(FIRST["text"], page)
        self.assertEqual(self.execute("SELECT count(*) FROM hug_records"), [(1,)])

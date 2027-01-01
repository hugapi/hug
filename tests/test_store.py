"""The message board needs the same append-only behavior on both adapters."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir, closing, redirect_stderr
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import hug
from hug import store

EMAIL = "private@example.invalid"
WHEN = datetime(2026, 12, 25, 10, 30, 45, 123, tzinfo=timezone(timedelta(hours=3)))


@dataclass(slots=True)
class Post:
    _email: str
    text: str
    created: datetime


@dataclass(frozen=True)
class Reading:
    count: int
    value: float
    valid: bool


def post(number):
    return Post(EMAIL, str(number), WHEN)


class CollectionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "board.sqlite3"

    def stores(self):
        yield store.memory()
        yield store.sqlite(self.path)

    def test_identical_timestamps_interleaved_insert_and_reopen(self):
        for db in self.stores():
            posts = db.collection("posts", Post)
            self.assertEqual(len(posts.recent().items), 0)
            ids = {posts.add(post(i)) for i in range(21)}
            self.assertEqual(len(ids), 21)
            first = posts.recent()
            self.assertEqual(list(first.items), [post(i) for i in range(20, 0, -1)])
            self.assertIsInstance(first.next_cursor, str)
            posts.add(post(21))
            last = posts.recent(cursor=first.next_cursor)
            self.assertEqual(list(last.items), [post(0)])
            self.assertIsNone(last.next_cursor)
        reopened = store.sqlite(self.path).collection("posts", Post)
        self.assertEqual(
            list(reopened.recent(limit=22).items),
            [post(i) for i in reversed(range(22))],
        )

    def test_private_fields_and_timestamps_are_snapshots(self):
        for db in self.stores():
            posts = db.collection("posts", Post)
            original = post(1)
            posts.add(original)
            original._email = "changed"
            saved = posts.recent().items[0]
            self.assertEqual(saved._email, EMAIL)
            self.assertEqual(saved.created.isoformat(), WHEN.isoformat())
            saved.text = "changed"
            self.assertEqual(posts.recent().items[0], post(1))

    def test_cursor_scope_and_bounds(self):
        for db in self.stores():
            posts = db.collection("posts", Post)
            other = db.collection("other", Post)
            posts.add(post(1))
            other.add(post(2))
            posts.add(post(3))
            cursor = posts.recent(limit=1).next_cursor
            with self.assertRaisesRegex(ValueError, "cursor"):
                other.recent(cursor)
            self.assertEqual(list(posts.recent(cursor).items), [post(1)])
            for invalid in (
                "",
                1,
                "01",
                "+1",
                "０",
                "1.0",
                "900",
                str(2**63),
                "9" * 5000,
            ):
                with self.assertRaisesRegex(ValueError, "cursor"):
                    posts.recent(invalid)
            for invalid in (0, -1, 101, False, 2.0):
                with self.assertRaisesRegex(ValueError, "limit"):
                    posts.recent(limit=invalid)

    def test_schema_changes_fail_without_writes(self):
        for db in self.stores():
            posts = db.collection("posts", Post)
            posts.add(post(1))
            changed = db.collection("posts", Reading)
            with self.assertRaisesRegex(ValueError, "Migrate"):
                changed.add(Reading(42, 1.0, True))
            with self.assertRaisesRegex(ValueError, "Migrate"):
                changed.recent()
            self.assertEqual(list(posts.recent().items), [post(1)])

    def test_types_are_checked_before_storage(self):
        @dataclass
        class Unsupported:
            payload: dict

        for db in self.stores():
            with self.assertRaises(TypeError):
                db.collection("bad", Unsupported)
            posts = db.collection("posts", Post)
            with self.assertRaisesRegex(ValueError, "timezone"):
                posts.add(Post(EMAIL, "sample", WHEN.replace(tzinfo=None)))
            readings = db.collection("readings", Reading)
            for invalid in (
                Reading(True, 1.0, True),
                Reading(2, float("nan"), False),
                Reading(3, 1.5, EMAIL),
            ):
                with self.assertRaises(ValueError) as caught:
                    readings.add(invalid)
                self.assertNotIn(EMAIL, str(caught.exception))
            with self.assertRaises(TypeError):
                readings.add(post(1))
        self.assertFalse(self.path.exists())

    def test_concurrent_appends(self):
        for db in self.stores():
            readings = db.collection("readings", Reading)
            data = [Reading(i, i / 2, i % 2 == 0) for i in range(20)]
            with ThreadPoolExecutor(max_workers=4) as pool:
                ids = list(pool.map(readings.add, data))
            self.assertEqual(len(set(ids)), 20)
            self.assertCountEqual(readings.recent().items, data)

    def test_failed_sqlite_commit_is_not_retried(self):
        posts = store.sqlite(self.path).collection("posts", Post)
        posts.add(post(1))
        connect = sqlite3.connect
        commits = []

        def reject_commit(action, operation, *unused):
            if action == sqlite3.SQLITE_TRANSACTION and operation == "COMMIT":
                commits.append(operation)
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        def failing(*args, **kwargs):
            connection = connect(*args, **kwargs)
            connection.set_authorizer(reject_commit)
            return connection

        with (
            patch.object(sqlite3, "connect", failing),
            self.assertRaises(sqlite3.DatabaseError),
        ):
            posts.add(post(2))
        self.assertEqual(commits, ["COMMIT"])
        self.assertEqual(list(posts.recent().items), [post(1)])

    def test_path_is_resolved_at_binding_and_creation_is_lazy(self):
        log = io.StringIO()
        with redirect_stderr(log), patch.dict(os.environ, HUG_INTERNAL_PORT="1234"):
            with chdir(self.path.parent):
                posts = store.sqlite(self.path.name).collection("posts", Post)
                posts.recent()
                self.assertFalse(self.path.exists())
            posts.add(post(1))
            posts.recent()
        self.assertTrue(self.path.exists())
        self.assertEqual(log.getvalue().count(str(self.path.resolve())), 1)
        self.assertNotIn(EMAIL, log.getvalue())

    def test_import_and_binding_need_no_sqlite_or_file(self):
        source = """
import sys
sys.path.insert(0, sys.argv[1])
from dataclasses import dataclass
from hug import store
@dataclass
class Item:
    text: str
posts = store.sqlite('board.sqlite3').collection('posts', Item)
if 'sqlite3' in sys.modules:
    raise RuntimeError('eager sqlite3 import')
"""
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                "-c",
                source,
                Path(hug.__file__).resolve().parents[1],
            ],
            check=True,
            cwd=self.path.parent,
            timeout=10,
        )
        self.assertEqual(list(self.path.parent.iterdir()), [])

    def test_snapshot_read_does_not_replay_initialization(self):
        @dataclass
        class Entry:
            value: int

            def __post_init__(self):
                self.value += 1

        for db in self.stores():
            entries = db.collection("items", Entry)
            entries.add(Entry(2))
            self.assertEqual(entries.recent().items[0].value, 3)

    def test_corrupt_storage_diagnostics_do_not_echo_private_data(self):
        posts = store.sqlite(self.path).collection("posts", Post)
        posts.add(post(1))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE hug_records SET payload=?", (EMAIL,))
        with self.assertRaises(ValueError) as caught:
            posts.recent()
        self.assertNotIn(EMAIL, str(caught.exception))

    def test_missing_storage_metadata_never_rebinds_surviving_rows(self):
        for i, damage in enumerate(
            (
                "DELETE FROM hug_collections WHERE name='posts'",
                "DROP TABLE hug_collections",
                "DROP TABLE hug_records",
            )
        ):
            with self.subTest(damage=damage):
                path = self.path.with_name(f"broken-{i}.sqlite3")
                posts = store.sqlite(path).collection("posts", Post)
                posts.add(post(1))
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute(damage)
                before = path.read_bytes()
                for operation in (posts.recent, lambda posts=posts: posts.add(post(2))):
                    with self.assertRaisesRegex(ValueError, "incomplete") as caught:
                        operation()
                    self.assertNotIn(EMAIL, str(caught.exception))
                    self.assertEqual(path.read_bytes(), before)

    def test_one_decoder_per_nonempty_page_even_with_concurrent_reads(self):
        posts = store.memory().collection("posts", Post)
        with patch.object(json, "JSONDecoder", wraps=json.JSONDecoder) as decoders:
            self.assertEqual(posts.recent().items, ())
            decoders.assert_not_called()
            for i in range(20):
                posts.add(post(i))
            ready = Barrier(2, timeout=5)

            def read(limit):
                ready.wait()
                return posts.recent(limit=limit).items

            with ThreadPoolExecutor(max_workers=2) as pool:
                short, full = pool.map(read, (5, 20))
            self.assertEqual(decoders.call_count, 2)
            self.assertEqual(short, full[:5])
            self.assertEqual(full, tuple(post(i) for i in reversed(range(20))))

    def test_stored_bytes_preserve_encoding_detection_and_duplicate_checks(self):
        posts = store.sqlite(self.path).collection("posts", Post)
        posts.add(post(1))
        with closing(sqlite3.connect(self.path)) as db, db:
            payload = db.execute("SELECT payload FROM hug_records").fetchone()[0]
            db.execute("UPDATE hug_records SET payload=?", (payload.encode("utf-16"),))
        self.assertEqual(posts.recent().items, (post(1),))
        with closing(sqlite3.connect(self.path)) as db, db:
            duplicate = '{"text":"other",' + payload[1:]
            db.execute("UPDATE hug_records SET payload=?", (duplicate.encode(),))
        with self.assertRaisesRegex(ValueError, "Invalid stored record"):
            posts.recent()

    def test_duplicate_keys_are_not_a_valid_stored_snapshot(self):
        posts = store.sqlite(self.path).collection("posts", Post)
        posts.add(post(1))
        with closing(sqlite3.connect(self.path)) as db, db:
            payload = db.execute("SELECT payload FROM hug_records").fetchone()[0]
            db.execute(
                "UPDATE hug_records SET payload=?", ('{"text":"other",' + payload[1:],)
            )
        with self.assertRaisesRegex(ValueError, "Invalid stored record") as caught:
            posts.recent()
        self.assertNotIn(EMAIL, str(caught.exception))

    def test_ignored_insert_never_returns_a_false_success(self):
        for table in ("hug_collections", "hug_records"):
            with self.subTest(table=table):
                path = self.path.with_name(table + ".sqlite3")
                db = store.sqlite(path)
                db.collection("other", Post).add(post(1))
                with closing(sqlite3.connect(path)) as conn, conn:
                    conn.execute(
                        f"CREATE TRIGGER ignore_insert BEFORE INSERT ON {table} "
                        "BEGIN SELECT RAISE(IGNORE); END"
                    )
                posts = db.collection("posts", Post)
                before = path.read_bytes()
                with self.assertRaisesRegex(ValueError, "did not insert"):
                    posts.add(post(2))
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(list(posts.recent().items), [])

    def test_append_restores_missing_collection_index(self):
        posts = store.sqlite(self.path).collection("posts", Post)
        posts.add(post(1))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP INDEX hug_recent")
        posts.add(post(2))
        with closing(sqlite3.connect(self.path)) as db:
            info = db.execute("PRAGMA index_info(hug_recent)").fetchall()
        self.assertEqual([row[2] for row in info], ["collection", "id"])

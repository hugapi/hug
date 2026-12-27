"""Check selective exports against live disposable SQLite snapshots."""

import json
import os
import sqlite3
import unittest
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hug import store


@dataclass
class Log:
    _group: str
    task: str
    minutes: int
    finished: datetime | None = None
    scheduled: time = time(11, 15)
    day: date = date(2026, 1, 1)
    token: str = "sensitive marker"


class Export(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.path = root / "source.db"
        self.out = root / "tasks.json"
        self.log = store.sqlite(self.path).collection("log", Log)

    def test_all_matches_and_no_hidden_columns(self):
        done = datetime(2026, 1, 1, 17, 12, 34, 567, tzinfo=UTC)
        for db in (store.memory(), store.sqlite(self.path)):
            log = db.collection("log", Log)
            for n in range(110):
                log.add(Log("private", 'Straße, "wood"\n', n, done if n else None))
            log.add(Log("other", "strasse", 0))
            log.add(Log("private", "paint", 0))
            columns = ["scheduled", "day", "minutes", "task", "finished"]
            written = log.export_json(
                self.out,
                columns=columns,
                where={"_group": "private"},
                between={"minutes": (0, 105)},
                contains={"task": "STRASSE"},
            )
            self.assertEqual(written, 105)
            document = self.out.read_text(encoding="utf-8")
            rows = json.loads(document)
            self.assertNotIn("sensitive marker", document)
            self.assertNotIn("private", document)
            self.assertEqual([item["minutes"] for item in rows], list(range(written)))
            self.assertEqual(list(rows[0]), columns)
            self.assertIsNone(rows[0]["finished"])
            self.assertEqual(rows[1]["finished"], done.isoformat())
            self.assertEqual(rows[1]["day"], "2026-01-01")
            self.assertEqual(rows[1]["scheduled"], "11:15:00")
            self.assertEqual(rows[1]["task"], 'Straße, "wood"\n')
            if os.name == "posix":
                self.assertEqual(self.out.stat().st_mode & 0o077, 0)
            self.out.unlink()

    def test_deny_implicit_columns_overwrite_and_sqlite_paths(self):
        for columns in (
            [],
            ["_group"],
            ["missing"],
            ["token"],
            ["task", "task"],
            "task",
            [None],
        ):
            with self.assertRaises(ValueError):
                self.log.export_json(self.out, columns=columns)
        with self.assertRaises(ValueError):
            self.log.export_json(self.out, columns=["minutes"], where={"_group": False})
        self.assertFalse(self.out.exists())
        for path in (self.path, Path(str(self.path) + "-wal")):
            with self.assertRaises(ValueError):
                self.log.export_json(path, columns=["task"])
            self.assertFalse(path.exists())
        self.assertEqual(self.log.export_json(self.out, columns=["task"]), 0)
        self.assertEqual(json.loads(self.out.read_bytes()), [])
        self.assertFalse(self.path.exists())
        self.log.add(Log("Kim", "Sand", 3))
        with self.assertRaises(FileExistsError):
            self.log.export_json(self.out, columns=["task"])
        self.assertEqual(json.loads(self.out.read_bytes()), [])

    def test_wal_writer_does_not_split_export_across_revisions(self):
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        self.log.add(Log("A", "One", 0))
        last = self.log.add(Log("A", "Two", 0))
        write = json.dump

        def concurrent(row, *args, **kwargs):
            if row["task"] == "One":
                self.log.update(last, 1, task="Changed")
                self.log.add(Log("A", "Three", 0))
            return write(row, *args, **kwargs)

        with patch.object(json, "dump", side_effect=concurrent):
            self.assertEqual(self.log.export_json(self.out, columns=["task"]), 2)
        self.assertEqual(
            json.loads(self.out.read_bytes()), [{"task": "One"}, {"task": "Two"}]
        )
        self.assertEqual(self.log.get(last).record.task, "Changed")
        self.assertEqual(self.log.count(), 3)

    def test_malformed_second_row_leaves_no_partial_data(self):
        self.log.add(Log("A", "One", 0))
        last = self.log.add(Log("A", "Two", 0))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "UPDATE hug_records SET payload='sensitive marker' WHERE id=?", (last,)
            )
        with self.assertRaisesRegex(ValueError, "Invalid stored") as err:
            self.log.export_json(self.out, columns=["task"])
        self.assertNotIn("sensitive marker", str(err.exception))
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

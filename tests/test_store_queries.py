"""Scoped searches and totals over the same stored values as paged results."""

import sqlite3
import unittest
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hug import store

START = datetime(2026, 12, 20, 9, tzinfo=UTC)
HOUR = timedelta(hours=1)


@dataclass
class Task:
    title: str
    minutes: int | None
    note: str | None = None
    started: datetime = START
    material: float = 0.0
    complete: bool = False
    _team: str = "east"


class Queries(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.path = folder / "workshop.db"

    def stores(self):
        yield store.memory()
        yield store.sqlite(self.path)

    def test_matches_all_predicates_before_paging_and_summing(self):
        for db in self.stores():
            jobs = db.collection("jobs", Task)
            first = jobs.add(Task("Large Straße sign", 10, "red"))
            jobs.add(Task("STRASSE", 50, "red", _team="west"))
            jobs.add(Task("Straße", 60, None))
            jobs.add(Task("Straße", 70, "blue"))
            last = jobs.add(Task("Straße", 5, "Red", START + HOUR))
            jobs.add(Task("Straße", 30, "Red", START + 2 * HOUR))
            query = {
                "where": {"_team": "east"},
                "between": {"started": (START, START + 2 * HOUR)},
                "contains": {"title": "strasse", "note": "RE"},
            }
            page = jobs.snapshots(limit=1, **query)
            self.assertEqual(page.items, (jobs.get(last),))
            rest = jobs.snapshots(page.next_cursor, limit=1, **query)
            self.assertEqual(rest.items, (jobs.get(first),))
            self.assertIsNone(rest.next_cursor)
            oldest = jobs.recent(limit=1, oldest_first=True, **query)
            self.assertEqual(oldest.items, (jobs.get(first).record,))
            self.assertEqual(jobs.count(**query), 2)
            self.assertEqual(jobs.sum("minutes", **query), 15)
            self.assertEqual(query["contains"]["note"], "RE")
            jobs.update(first, 1, title="replacement")
            jobs.delete(last, 1)
            self.assertEqual(jobs.count(**query), 0)
            self.assertEqual(jobs.sum("minutes", **query), 0)

    def test_literal_substrings_and_nullable_fields(self):
        for db in self.stores():
            jobs = db.collection("tasks", Task)
            jobs.add(Task("Paint_%", 5, ""))
            jobs.add(Task("Paint 100", 15, None))
            jobs.add(Task("Repairs", None, "done"))
            self.assertEqual(jobs.count(contains={"title": "_%"}), 1)
            self.assertEqual(jobs.count(contains={"title": " Paint"}), 0)
            self.assertEqual(jobs.count(contains={"note": ""}), 2)
            self.assertEqual(jobs.count(where={"note": None}), 1)
            self.assertEqual(jobs.sum("minutes"), 20)
            self.assertEqual(jobs.sum("minutes", contains={"note": "one"}), 0)

    def test_aggregates_use_all_pages_and_reject_invalid_types(self):
        for db in self.stores():
            jobs = db.collection("tasks", Task)
            self.assertEqual(jobs.count(), 0)
            self.assertEqual(jobs.sum("minutes"), 0)
            self.assertIs(type(jobs.sum("material")), float)
            for name in ("complete", "_team", "started", "unknown"):
                with self.assertRaisesRegex(ValueError, "int or float"):
                    jobs.sum(name)
            for contains in (
                {"title": 1},
                {"note": None},
                {"minutes": "1"},
                {"missing": "fictional-private-value"},
            ):
                with self.assertRaisesRegex(ValueError, "text field") as caught:
                    jobs.snapshots(contains=contains)
                self.assertNotIn("fictional-private-value", str(caught.exception))
            self.assertFalse(self.path.exists())
            for n in range(103):
                jobs.add(Task("Test", 1, material=0.25))
            self.assertEqual(jobs.count(), 103)
            self.assertEqual(jobs.sum("minutes"), 103)
            self.assertEqual(jobs.sum("material"), 25.75)

    def test_total_uses_one_database_snapshot_across_concurrent_insert(self):
        db = store.sqlite(self.path)
        jobs = db.collection("jobs", Task)
        jobs.add(Task("One", 10))
        jobs.add(Task("Two", 20))
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
        writer = store.sqlite(self.path).collection("jobs", Task)
        original = jobs._values

        def insert_after_first_read(*args):
            if read.call_count == 1:
                writer.add(Task("Three", 30))
            return original(*args)

        with patch.object(jobs, "_values", side_effect=insert_after_first_read) as read:
            self.assertEqual(jobs.sum("minutes"), 30)
        self.assertEqual(jobs.sum("minutes"), 60)

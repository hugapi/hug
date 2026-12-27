"""Reading one page's related records without one lookup per displayed row."""

import sqlite3
import unittest
from dataclasses import dataclass
from itertools import repeat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hug import store


@dataclass
class Project:
    title: str
    _owner: str


class ReadMany(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "workshop.db"

    def stores(self):
        yield store.memory()
        yield store.sqlite(self.path)

    def test_order_repeats_detached_values_and_stale_correction(self):
        for db in self.stores():
            projects = db.collection("projects", Project)
            first = projects.add(Project("Door", "Jo"))
            second = projects.add(Project("Drawer", "Jo"))
            ids = (second, first, second)
            snapshots = projects.get_many(iter(ids), where={"_owner": "Jo"})
            self.assertEqual(list(snapshots), [second, first])
            self.assertEqual(
                [snapshots[k].record.title for k in ids], ["Drawer", "Door", "Drawer"]
            )
            snapshots[first].record.title = "Draft"
            self.assertEqual(projects.get(first).record.title, "Door")
            latest = projects.update(first, 1, title="Window")
            self.assertEqual(projects.get_many([first]), {first: latest})
            with self.assertRaises(store.Conflict):
                projects.update(first, snapshots[first].revision, title="Stale")
            with db.transaction():
                projects.update(first, latest.revision, _owner="Kim")
                with self.assertRaises(store.Conflict):
                    projects.get_many([second, first], where={"_owner": "Jo"})
                self.assertEqual(
                    projects.get_many([first], where={"_owner": "Kim"})[first].revision,
                    3,
                )
            with self.assertRaises(store.Conflict):
                projects.get_many([first], where={"_owner": "Jo"})

    def test_missing_deleted_foreign_and_hidden_refuse_the_whole_read(self):
        for db in self.stores():
            projects = db.collection("projects", Project)
            public = projects.add(Project("Door", "Jo"))
            hidden = projects.add(Project("Private", "Kim"))
            removed = projects.add(Project("Old", "Jo"))
            projects.delete(removed, 1)
            foreign = db.collection("drafts", Project).add(Project("Draft", "Jo"))
            for unavailable in (hidden, removed, foreign, 999):
                with self.assertRaises(store.Conflict) as refusal:
                    projects.get_many([public, unavailable], where={"_owner": "Jo"})
                with self.assertRaises(store.Conflict) as missing:
                    projects.get(999)
                self.assertEqual(str(refusal.exception), str(missing.exception))

    def test_validate_even_empty_filters_and_bounded_iterators_without_creating_files(
        self,
    ):
        for db in self.stores():
            projects = db.collection("projects", Project)
            self.assertEqual(projects.get_many([]), {})
            for bad in (True, 0, -1, 2**63, 1.0, "2"):
                with self.assertRaises(ValueError):
                    projects.get_many([1, bad])
            for bad in ("", b"Z", bytearray(b"1")):
                with self.assertRaises(TypeError):
                    projects.get_many(bad)
            for scope in ({"unknown": "Jo"}, {"_owner": None}):
                with self.assertRaises(ValueError):
                    projects.get_many([], where=scope)
            with self.assertRaisesRegex(ValueError, "100"):
                projects.get_many(repeat(1))
            with self.assertRaises(store.Conflict):
                projects.get_many([1])
            self.assertFalse(self.path.exists())

    def test_five_row_page_uses_one_related_query_and_fresh_data_on_refresh(self):
        db = store.sqlite(self.path)
        projects = db.collection("projects", Project)
        with db.transaction():
            first, second, *others = [
                projects.add(Project(f"Project {i}", "Jo")) for i in range(100)
            ]
        self.assertEqual(len(projects.get_many([first, second, *others])), 100)
        ids = [first, second, second, first, second]
        statements = []
        connect = sqlite3.connect

        def traced(*args, **kwargs):
            connection = connect(*args, **kwargs)
            connection.set_trace_callback(statements.append)
            return connection

        def reads():
            return sum("payload FROM hug_records" in sql for sql in statements)

        with patch.object(sqlite3, "connect", traced):
            expected = [projects.get(identifier) for identifier in ids]
            self.assertEqual(reads(), 5)
            statements.clear()
            related = projects.get_many(ids, where={"_owner": "Jo"})
            self.assertEqual([related[i] for i in ids], expected)
            self.assertEqual(reads(), 1)
        other = store.sqlite(self.path).collection("projects", Project)
        other.update(first, 1, title="New title")
        self.assertEqual(projects.get_many(ids)[first].record.title, "New title")

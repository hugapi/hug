"""Explicit projection from detached snapshot to public row."""

import inspect
import unittest
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from hug._projection import compile_result

from hug import store


@dataclass(slots=True)
class Task:
    title: str
    started: datetime
    _owner: str
    password: str
    newer: str = "unselected"


class SnapshotRows(unittest.TestCase):
    def test_pages_keep_scope_cursor_and_observed_revision(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "records.sqlite3"
        for db in store.memory(), store.sqlite(path):
            tasks = db.collection("tasks", Task)
            now = datetime(2026, 6, 20, tzinfo=UTC)
            task = Task("Saw", now, "Jo", "private-canary")
            first = tasks.add(task)
            second = tasks.add(task)
            tasks.add(Task("Other", now, "Kim", "private-canary"))
            scope = {"_owner": "Jo"}
            page = tasks.snapshots(limit=1, where=scope)
            tasks.update(second, 1, title="Changed")
            mapped = page.map(
                lambda item: item.row(
                    "title", with_revision=True, date=item.record.started.isoformat()
                )
            )
            self.assertEqual(mapped.next_cursor, page.next_cursor)
            (row,) = mapped.items
            self.assertEqual(
                row,
                {
                    "entry": second,
                    "revision": 1,
                    "title": "Saw",
                    "date": now.isoformat(),
                },
            )
            self.assertNotIn(
                "private-canary", str(compile_result(inspect.Signature.empty)(mapped))
            )
            with self.assertRaises(store.Conflict):
                tasks.update(row["entry"], row["revision"], title="Stale")
            row["title"] = "Edited row"
            self.assertEqual(page.items[0].record.title, "Saw")
            self.assertEqual(tasks.get(second).row("title"), {"title": "Changed"})
            older = tasks.snapshots(mapped.next_cursor, 1, where=scope)
            self.assertEqual([item.id for item in older.items], [first])

    def test_disclosure_and_collisions(self):
        @dataclass
        class Entry:
            entry: str = "local"
            revision: int = 0
            with_revision: bool = False

        item = store.Snapshot(10, 3, Entry())
        self.assertEqual(
            item.row("entry", "revision", "with_revision"),
            {"entry": "local", "revision": 0, "with_revision": False},
        )
        self.assertEqual(
            item.row(status=None, number=0.0, accepted=False),
            {"status": None, "number": 0.0, "accepted": False},
        )
        with self.assertRaises(TypeError):
            item.row("entry", with_revision=1)
        for names, display in [
            ((), {}),
            (("absent",), {}),
            (("revision", "revision"), {}),
            (("entry",), {"entry": "other"}),
            (("revision",), {"with_revision": True}),
            (("entry",), {"with_revision": True}),
            ((), {"with_revision": True, "entry": 10}),
            ((), {"password": "private-canary"}),
            ((), {"_internal": "private-canary"}),
            ((), {"two.words": "private-canary"}),
        ]:
            with self.assertRaises(ValueError) as raised:
                item.row(*names, **display)
            self.assertNotIn("private-canary", str(raised.exception))

    def test_no_inferred_fields_conversion_or_getters(self):
        task = Task("Saw", datetime.now(UTC), "Jo", "private-canary")
        item = store.Snapshot(1, 1, task)
        for key in ("_owner", "password", "started"):
            with self.assertRaises(ValueError):
                item.row(key)
        for value in (task, [], {}, lambda: self.fail("called"), float("inf"), 2**63):
            with self.assertRaises(ValueError):
                item.row(note=value)

        @dataclass
        class Desk:
            name: str

        data = Desk("Reading")
        Desk.name = property(lambda _: self.fail("evaluated descriptor"))
        with self.assertRaises(ValueError):
            store.Snapshot(1, 1, data).row("name")

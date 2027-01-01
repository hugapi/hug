"""hug.store. hug-dev and hug-storage alone must pass the same tests."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated

import hug

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

ALONE = hug._dev is None


@unittest.skipUnless(find_spec("_hug_storage"), "needs hug-storage")
class Storage(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_text_rules_survive_storage(self):
        @dataclass
        class Item:
            address: Annotated[str, hug.Email()]
            name: Annotated[str, hug.NonEmpty()]

        items = hug.store.memory().collection("items", Item)
        for item in (Item("bad", "Tea"), Item("ok@example.org", " ")):
            with self.assertRaises(hug.InputError):
                items.add(item)
        key = items.add(Item("ok@example.org", "Tea"))
        for change in ({"address": "bad"}, {"name": " "}):
            with self.assertRaises(hug.InputError):
                items.update(key, 1, **change)
        self.assertEqual(items.recent().items[0].name, "Tea")

    def test_a_file_from_before_still_opens(self):
        """And gives the same records, which can still be changed."""
        import stored_records

        path = self.folder / "old.sqlite3"
        with closing(sqlite3.connect(path)) as connection:
            connection.executescript(stored_records.STORED.read_text("utf-8"))
        projects, orders, _ = stored_records.collections(hug.store.sqlite(path))
        new = stored_records.collections(hug.store.sqlite(self.folder / "new.sqlite3"))
        stored_records.fill(hug.store.sqlite(self.folder / "new.sqlite3"))
        for old, fresh in ((projects, new[0]), (orders, new[1])):
            kept = [vars(row.record) for row in old.snapshots().items]
            self.assertEqual(
                [{k: str(v) for k, v in row.items()} for row in kept],
                [
                    {k: str(v) for k, v in vars(row.record).items()}
                    for row in fresh.snapshots().items
                ],
            )
        tea = orders.snapshots(where={"name": "tea"}).items[0]
        self.assertEqual(tea.record.day, date(2027, 1, 2))
        changed = orders.update(tea.id, tea.revision, weight=3.0)
        self.assertEqual(changed.record.weight, 3.0)

    def test_the_rules_hold_for_saved_data(self):
        import stored_records

        store = hug.store.memory()
        projects, orders, order = stored_records.collections(store)
        first = projects.add(stored_records.Project("Garden", "ada"))
        for field, wrong in (
            ("weight", {"weight": 0.0}),
            ("weight", {"weight": float("nan")}),
            ("name", {"name": "a" * 21}),
            ("minutes", {"minutes": -1}),
            ("reason", {"urgent": True}),
            ("size", {"size": "m"}),
            ("day", {"day": "2027-01-02"}),
            ("project", {"project": first + 1}),
        ):
            with (
                self.subTest(wrong=wrong),
                self.assertRaises((ValueError, hug.store.Conflict)) as caught,
            ):
                orders.add(order(**{"name": "tea", "weight": 1.0} | wrong))
            if isinstance(caught.exception, hug.InputError):
                self.assertEqual(caught.exception.field, field)
        self.assertEqual(orders.count(), 0)
        with self.assertRaises(hug.InputError):
            projects.add(stored_records.Project("Garden", "bob"))
        with self.assertRaises(hug.store.Conflict):
            projects.update(first, 9, title="Other")

    def test_a_whole_number_beyond_any_float(self):
        from hug._record_rules import _compiled

        rule = _compiled("float", '{"ge": 0}')
        for value, fits in ((3, True), (3.5, True), (-1, False), (10**400, False)):
            self.assertIs(rule.accepts(value), fits)
        self.assertFalse(rule.accepts(True))

    def test_a_page_of_records(self):
        """A page is a result with a meaning that every interface knows."""

        @dataclass
        class Note:
            text: Annotated[str, hug.Length(max=9)]
            _author: str = "ada"

        notes = hug.store.memory().collection("notes", Note)
        for number in range(3):
            notes.add(Note(f"note {number}"))
        page = notes.recent(limit=2)
        self.assertIsInstance(page, hug.Page)
        rest = notes.recent(cursor=page.next_cursor, limit=2)
        self.assertEqual([n.text for n in (*page.items, *rest.items)][-1], "note 0")
        if find_spec("_hug_http"):
            group = hug.Group()

            @group.get("/notes")
            def recent(cursor: str | None = None) -> hug.Page[Note]:
                return notes.recent(cursor, 2)

            with hug.TestClient(group) as client:
                found = client.get("/notes").json()
            self.assertEqual(found["items"], [{"text": "note 2"}, {"text": "note 1"}])

    @unittest.skipUnless(ALONE, "hug-dev loads more")
    def test_it_brings_no_interface(self):
        source = (
            "import sys, hug\nfrom dataclasses import dataclass\n"
            "@dataclass\nclass A:\n    b: int\n"
            "hug.store.memory().collection('a', A).add(A(1))\n"
            "import json; print(json.dumps(sorted(sys.modules)))\n"
        )
        done = subprocess.run(
            [sys.executable, "-I", "-c", source],
            capture_output=True,
            text=True,
            check=True,
        )
        loaded = set(json.loads(done.stdout))
        self.assertFalse(loaded & {"curses", "http.server", "asyncio", "argparse"})
        parts = {name for name in loaded if name.startswith("_hug")}
        # The core asks each package for its folder, which loads nothing more.
        self.assertLessEqual(parts, {"_hug_storage", "_hug_http", "_hug_tui"})


@unittest.skipIf(find_spec("_hug_storage"), "hug-storage is here")
class Missing(unittest.TestCase):
    def test_what_to_install(self):
        for use in (lambda: hug.store, lambda: hug.Reference, lambda: hug.Unique):
            with self.assertRaisesRegex(ImportError, r"hug\[storage\]"):
                use()


if __name__ == "__main__":
    unittest.main()

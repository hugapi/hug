"""Archive is a choice policy. It leaves historical records and owners intact."""

import unittest
from dataclasses import dataclass
from typing import Annotated

import hug


@dataclass
class Project:
    title: str
    _owner: str
    archived: bool = False
    pending: bool | None = None


class Archive(unittest.TestCase):
    def setUp(self):
        self.db = hug.store.memory()
        self.projects = self.db.collection("projects", Project)
        self.key = self.projects.add(Project("Casting", "A"))

    def test_requires_boolean(self):
        for archived in ("missing", "title", "pending", False):
            with self.assertRaisesRegex(ValueError, "boolean"):
                hug.Reference(self.projects, label="title", archived=archived)

    def test_stale_assignments_denied_and_history_preserved(self):
        link = hug.Reference(
            self.projects, label="title", owner="_owner", archived="archived"
        )

        @dataclass
        class Entry:
            project: Annotated[int, link]
            author: str
            note: str = ""

        entries = self.db.collection("entries", Entry, reference_owner="author")
        self.assertEqual(link.search(actor="B").items, ())
        self.assertEqual(link.search(actor="A").items[0]["id"], str(self.key))
        original = entries.add(Entry(self.key, "A"))
        other = self.projects.add(Project("Welding", "A"))
        active = entries.add(Entry(other, "A"))
        self.projects.update(self.key, 1, archived=True)
        self.assertEqual(link.search("cast", actor="A").items, ())
        with self.assertRaises(hug.store.Conflict):
            link.resolve(self.key, actor="A")
        with self.assertRaises(hug.store.Conflict):
            entries.add(Entry(self.key, "A"))
        with self.assertRaises(hug.store.Conflict):
            entries.update(active, 1, project=self.key)
        with self.assertRaises(hug.store.Conflict):
            entries.update(original, 1, author="B")
        with self.assertRaises(hug.store.Conflict):
            self.projects.delete(self.key, 2)
        entries.update(original, 1, note="Revised")

        @dataclass
        class Revised(Entry):
            minutes: int | None = None

        revised = self.db.collection("entries", Revised, reference_owner="author")
        self.assertEqual(revised.migrate().records, 2)
        self.assertEqual(
            revised.get(original).record, Revised(self.key, "A", "Revised")
        )
        self.projects.update(self.key, 2, archived=False)
        revised.update(active, 1, project=self.key)
        self.assertEqual(link.resolve(self.key, actor="A").record.title, "Casting")

    def test_backfill_cannot_establish_archived_link(self):
        @dataclass
        class Note:
            text: str

        old = self.db.collection("notes", Note)
        old.add(Note("Unsorted"))
        self.projects.update(self.key, 1, archived=True)
        link = hug.Reference(self.projects, label="title", archived="archived")
        key = self.key

        @dataclass
        class Linked(Note):
            project: Annotated[int, link] = key

        new = self.db.collection("notes", Linked)
        with self.assertRaises(hug.store.Conflict):
            new.migrate()
        self.assertEqual(old.count(), 1)

    def test_add_policy_before_retiring_first_target(self):
        def table(**policy):
            ref = hug.Reference(self.projects, label="title", **policy)

            @dataclass
            class Entry:
                project: Annotated[int, ref]

            return self.db.collection("entries", Entry), Entry

        old, entry = table()
        key = old.add(entry(self.key))
        new, revised = table(archived="archived")
        with self.assertRaises(ValueError):
            new.migrate()
        self.projects.update(self.key, 1, archived=True)
        with self.assertRaises(hug.store.Conflict):
            new.plan_migration(link="project")
        with self.assertRaises(hug.store.Conflict):
            new.migrate(link="project")
        self.projects.update(self.key, 2, archived=False)
        self.assertEqual(new.migrate(link="project").records, 1)
        self.projects.update(self.key, 3, archived=True)
        self.assertEqual(new.get(key).record, revised(self.key))
        with self.assertRaises(hug.store.Conflict):
            new.add(revised(self.key))
        with self.assertRaises(ValueError):
            old.migrate(link="project")

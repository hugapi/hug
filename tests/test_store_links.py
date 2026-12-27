"""Typed edges on disposable workshop records, including independent writers."""

import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field, make_dataclass
from datetime import UTC, datetime, time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from typing import Annotated

import hug
from hug import store


@dataclass
class Project:
    title: str
    _owner: str


def tables(db, *, scoped=True):
    projects = db.collection("projects", Project)
    link = hug.Reference(projects, label="title", owner="_owner" if scoped else None)

    @dataclass
    class Entry:
        project: Annotated[int, link] | None
        _author: str

    return (
        projects,
        db.collection("entries", Entry, reference_owner="_author" if scoped else None),
        Entry,
    )


class Links(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "workshop.sqlite3"

    def test_declaration_has_no_io_and_refuses_ambiguous_or_cross_store(self):
        db = store.sqlite(self.path)
        projects, _, entry = tables(db)
        for field_name in (None, "typo", "project"):
            with self.assertRaisesRegex(ValueError, "reference_owner"):
                db.collection("bad", entry, reference_owner=field_name)
        with self.assertRaisesRegex(ValueError, "same store"):
            store.sqlite(self.path).collection(
                "other", entry, reference_owner="_author"
            )
        with self.assertRaisesRegex(ValueError, "same store"):
            db.collection("projects", entry, reference_owner="_author")
        link = hug.Reference(projects, label="title")
        for hint in (Annotated[int, link, link], Annotated[str, link]):
            with self.assertRaisesRegex(TypeError, "one Reference"):
                db.collection("bad", make_dataclass("Bad", [("project", hint)]))
        self.assertFalse(self.path.exists())

    def test_scoped_add_update_and_unlink_after_restart(self):
        projects, entries, entry = tables(store.sqlite(self.path))
        mine = projects.add(Project("Inlay", "Sam"))
        theirs = projects.add(Project("Inlay", "Jo"))
        for value in (theirs, 0, -1, 999):
            with self.assertRaises(store.Conflict) as failure:
                entries.add(entry(value, "Sam"), operation="A")
            self.assertNotIn("Jo", str(failure.exception))
        self.assertEqual(entries.count(), 0)
        key = entries.add(entry(mine, "Sam"), operation="A")
        self.assertEqual(entries.add(entry(mine, "Sam"), operation="A"), key)
        before = entries.get(key)
        for proposal in ({"_author": "Jo"}, {"project": theirs}):
            with self.assertRaises(store.Conflict):
                entries.update(key, 1, **proposal)
        self.assertEqual(entries.get(key), before)
        # This writer only knows the Project class.
        parents = store.sqlite(self.path).collection("projects", Project)
        with self.assertRaisesRegex(store.Conflict, "Unlink"):
            parents.delete(mine, 1)
        with self.assertRaisesRegex(store.Conflict, "Unlink"):
            parents.update(mine, 1, _owner="Jo")
        parents.update(mine, 1, title="Inlaid", _owner="Sam")
        entries.update(key, 1, project=None)
        parents.update(mine, 2, _owner="Jo")
        parents.delete(mine, 3)
        with self.assertRaises(store.Conflict):
            entries.update(key, 2, project=mine)
        entries.update(key, 2, project=theirs, _author="Jo")
        entries.delete(key, 3)
        parents.delete(theirs, 1)

    def test_public_link_still_restricts_delete_and_stale_mapping(self):
        db = store.memory()
        projects, entries, entry = tables(db, scoped=False)
        key = projects.add(Project("Inlay", "Sam"))
        child = entries.add(entry(key, "Jo"))
        projects.update(key, 1, _owner="Jo")
        with self.assertRaises(store.Conflict):
            projects.delete(key, 2)
        other = db.collection("other", Project)
        for hint in (
            int | None,
            Annotated[int | None, hug.Reference(other, label="title")],
        ):
            changed = db.collection(
                "entries", make_dataclass("Bad", [("project", hint), ("_author", str)])
            )
            with self.assertRaisesRegex(ValueError, "schema changed"):
                changed.delete(child, 1)
            with self.assertRaisesRegex(ValueError, "field additions"):
                changed.plan_migration()
        with self.assertRaisesRegex(ValueError, "schema changed"):
            tables(db)[1].get(child)
        self.assertEqual(entries.count(), 1)

    def test_racing_parent_delete_and_add_allow_one_commit(self):
        projects, entries, entry = tables(store.sqlite(self.path))
        other = store.sqlite(self.path).collection("projects", Project)
        ready = Barrier(2, timeout=5)

        def commit(write, *args):
            ready.wait()
            try:
                write(*args)
                return True
            except store.Conflict:
                return False

        with ThreadPoolExecutor(2) as pool:
            for _ in range(8):
                key = projects.add(Project("Design", "Sam"))
                child = pool.submit(commit, entries.add, entry(key, "Sam"))
                parent = pool.submit(commit, other.delete, key, 1)
                self.assertNotEqual(child.result(timeout=10), parent.result(timeout=10))
                self.assertEqual(
                    entries.count(where={"project": key}), int(child.result())
                )
        self.assertEqual(entries.count(), projects.count())

    def test_link_requires_exact_promotion_and_preserves_rows_and_replay(self):
        db = store.sqlite(self.path)
        projects, linked, entry = tables(db, scoped=False)
        key = projects.add(Project("Fence", "Sam"))
        legacy = make_dataclass("Legacy", [("project", int | None), ("_author", str)])
        old = db.collection("entries", legacy)
        first = old.add(legacy(key, "Jo"), operation="begin")
        second = old.add(legacy(None, "Jo"))
        old.update(second, 1, _author="Sam")
        before = old.snapshots()
        copy = self.path.with_name("copy.db")
        original = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "link="):
            linked.plan_migration()
        with self.assertRaisesRegex(ValueError, "declared Reference"):
            linked.migrate(link="missing", backup=copy)
        plan = linked.plan_migration(link="project")
        self.assertEqual(plan, store.Migration(("project",), 2))
        with self.assertRaisesRegex(ValueError, "backup"):
            linked.migrate(link="project")
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(copy.exists())
        self.assertEqual(linked.migrate(link="project", backup=copy), plan)
        self.assertEqual(
            store.sqlite(copy).collection("entries", legacy).snapshots(), before
        )
        self.assertEqual(linked.migrate(link="project"), store.Migration((), 0))
        self.assertEqual(linked.get(second).revision, 2)
        self.assertIsNone(linked.get(second).record.project)
        self.assertEqual(linked.add(entry(key, "Jo"), operation="begin"), first)
        with self.assertRaisesRegex(ValueError, "schema changed"):
            old.get(first)
        with self.assertRaises(store.Conflict):
            projects.delete(key, 1)
        # A second link choice cannot retarget a promoted field.
        with self.assertRaisesRegex(ValueError, "one existing integer"):
            tables(db)[1].plan_migration(link="project")

    def test_link_rechecks_orphans_and_owner_changes_without_repairing_rows(self):
        db = store.sqlite(self.path)
        projects, linked, _ = tables(db)
        legacy = make_dataclass("Legacy", [("project", int | None), ("_author", str)])
        old = db.collection("entries", legacy)
        key = projects.add(Project("Bench", "Sam"))
        for _ in range(101):
            old.add(legacy(key, "Sam"))
        last = old.add(legacy(key, "private-canary"))
        with self.assertRaises(store.Conflict) as denied:
            linked.plan_migration(link="project")
        self.assertNotIn("private-canary", str(denied.exception))
        old.update(last, 1, _author="Sam")
        self.assertEqual(linked.plan_migration(link="project").records, 102)
        projects.update(key, 1, _owner="Jo")
        before = old.snapshots()
        copy = self.path.with_name("before.db")
        with self.assertRaises(store.Conflict):
            linked.migrate(link="project", backup=copy)
        self.assertEqual(old.snapshots(), before)
        self.assertEqual(
            store.sqlite(copy).collection("entries", legacy).snapshots(), before
        )
        projects.delete(key, 2)
        with self.assertRaises(store.Conflict):
            linked.plan_migration(link="project")
        self.assertEqual(old.count(), 102)

    def test_link_plan_never_runs_record_rules_and_application_needs_consent(self):
        db = store.memory()
        projects = db.collection("projects", Project)
        key = projects.add(Project("Stencil", "Jo"))
        legacy = make_dataclass("Legacy", [("project", int)])
        db.collection("entries", legacy).add(legacy(key))
        calls = []

        def allowed(project):
            calls.append(project)
            return True

        @hug.require(allowed, field="project", message="Choose a permitted project.")
        @dataclass
        class Linked:
            project: Annotated[int, hug.Reference(projects, label="title")]

        entries = db.collection("entries", Linked)
        plan = entries.plan_migration(link="project")
        with self.assertRaisesRegex(ValueError, "check_requirements=True"):
            entries.migrate(link="project")
        self.assertEqual(calls, [])
        self.assertEqual(entries.migrate(link="project", check_requirements=True), plan)
        self.assertEqual(calls, [key])

    def test_link_rejects_unrelated_changes_and_rolls_back_extra_writes(self):
        db = store.sqlite(self.path)
        projects, linked, _ = tables(db, scoped=False)
        key = projects.add(Project("Bell", "Jo"))
        legacy = make_dataclass("Legacy", [("project", int | None), ("_author", str)])
        old = db.collection("entries", legacy)
        first = old.add(legacy(key, "Jo"))
        ref = hug.Reference(projects, label="title")
        for columns in [
            [("project", Annotated[int, ref]), ("_author", str)],
            [
                ("project", Annotated[int | None, ref]),
                ("_author", str),
                ("extra", str, ""),
            ],
        ]:
            changed = db.collection("entries", make_dataclass("Changed", columns))
            with self.assertRaisesRegex(ValueError, "one existing integer"):
                changed.plan_migration(link="project")

        with closing(sqlite3.connect(self.path)) as sql:
            sql.execute(
                "CREATE TRIGGER more AFTER UPDATE ON hug_collections "
                "BEGIN DELETE FROM hug_records; END"
            )
        with self.assertRaisesRegex(ValueError, "exactly the planned migration"):
            linked.migrate(link="project", backup=self.path.with_name("original.db"))
        self.assertEqual(old.get(first).record.project, key)
        self.assertEqual(projects.count(), 1)

    def test_migration_rechecks_all_links_and_stale_handles(self):
        db = store.memory()
        projects = db.collection("projects", Project)
        key = projects.add(Project("Cast", "Sam"))

        @dataclass
        class Note:
            _author: str

        old = db.collection("notes", Note)
        old.add(Note("Sam"))
        other = old.add(Note("Jo"))
        ref = hug.Reference(projects, label="title", owner="_owner")

        @dataclass
        class Linked(Note):
            project: Annotated[int | None, ref] = key

        new = db.collection("notes", Linked, reference_owner="_author")
        with self.assertRaises(store.Conflict):
            new.migrate()
        self.assertEqual(old.count(), 2)
        old.update(other, 1, _author="Sam")
        self.assertEqual(new.migrate().records, 2)
        with self.assertRaisesRegex(ValueError, "schema changed"):
            old.add(Note("Jo"))
        with self.assertRaises(store.Conflict):
            projects.delete(key, 1)

        @dataclass
        class WithNote(Project):
            note: str = ""

        db.collection("projects", WithNote).migrate()
        with self.assertRaisesRegex(ValueError, "schema changed"):
            new.add(Linked("Sam", key))


class StoredScalars(unittest.TestCase):
    def test_tightening_bounds_allows_explicit_correction_and_rechecks_backfills(self):
        @dataclass
        class Task:
            count: int

        @dataclass
        class Counted:
            count: Annotated[int, hug.Range(ge=0)]

        @dataclass
        class Named(Counted):
            name: str = ""

        db = store.memory()
        old = db.collection("tasks", Task)
        good = old.add(Task(0))
        bad = old.add(Task(-1))
        new = db.collection("tasks", Named)
        with self.assertRaises(hug.InputError):
            new.migrate()
        counted = db.collection("tasks", Counted)
        self.assertEqual(counted.get(bad).record.count, -1)
        counted.update(bad, 1, count=3)
        self.assertEqual(new.migrate().records, 2)
        self.assertEqual(new.get(good).revision, 1)
        self.assertEqual(new.get(bad).revision, 2)

    def test_local_schedule_and_generated_instant(self):
        stamps = []

        def stamp():
            stamps.append(datetime.now(UTC))
            return stamps[-1]

        @dataclass(frozen=True, slots=True)
        class Slot:
            start: time
            stop: time | None = None
            created: datetime = field(default_factory=stamp, init=False)

        db = store.memory()
        slots = db.collection("slots", Slot)
        start = time(9, 30, 0, 123)
        key = slots.add(Slot(start))
        slots.update(key, 1, stop=time(10))
        saved = db.collection("slots", Slot).get(key)
        self.assertEqual(saved.record.start, start)
        self.assertEqual(saved.record.created, stamps[0])
        self.assertEqual(slots.count(between={"start": (time(9), time(10))}), 1)
        self.assertEqual(len(stamps), 1)
        for invalid in (time(1, fold=1), time(1, tzinfo=UTC)):
            with self.assertRaisesRegex(ValueError, "local wall time"):
                slots.update(key, 2, start=invalid)
        self.assertEqual(slots.get(key), saved)

    def test_scalar_contracts_reject_invalid_writes_and_migration_defaults(self):
        @dataclass
        class Job:
            title: Annotated[str, hug.Length(min=1)]
            hours: Annotated[float | None, hug.Range(ge=0.0)] = None
            minutes: Annotated[int, hug.Duration("minutes")] | None = None

        db = store.memory()
        jobs = db.collection("jobs", Job)
        for item in (Job(""), Job("A", -0.5), Job("A", minutes=-1)):
            with self.assertRaises(hug.InputError):
                jobs.add(item)
        key = jobs.add(Job("A", 0.0, 0))
        for change in ({"title": ""}, {"minutes": -1}, {"hours": -1.0}):
            with self.assertRaises(hug.InputError) as error:
                jobs.update(key, 1, **change)
            self.assertIn(error.exception.field, change)
        jobs.update(key, 1, hours=None, minutes=None)

        @dataclass
        class ChangedUnits(Job):
            minutes: Annotated[int, hug.Duration("seconds")] | None = None

        with self.assertRaisesRegex(ValueError, "schema changed"):
            db.collection("jobs", ChangedUnits).get(key)

        @dataclass
        class Expanded(Job):
            strokes: Annotated[int, hug.Range(ge=1)] = 0

        changed = db.collection("jobs", Expanded)
        for action in (changed.plan_migration, changed.migrate):
            with self.assertRaises(hug.InputError):
                action()
        self.assertEqual(jobs.get(key).revision, 2)

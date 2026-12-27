"""Explicit, backed-up schema additions on disposable workshop logs."""

import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field, make_dataclass
from datetime import date, datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from hug import store

WHEN = datetime(2026, 4, 5, 6, 7, 8, 9, tzinfo=timezone(timedelta(hours=3)))
PRIVATE = "fictional-private-shelf"


@dataclass(frozen=True, slots=True)
class Job:
    title: str
    _shelf: str
    started: datetime


@dataclass(frozen=True, slots=True)
class Expanded(Job):
    finished: datetime | None
    note: str = ""
    public: bool = False
    minutes: int = 0
    due: date = date(2026, 5, 1)
    checked: datetime = WHEN


class MigrationTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.path = folder / "log.db"
        self.copy = folder / "before.db"
        self.file = store.sqlite(self.path)
        self.job = Job("paint", PRIVATE, WHEN)

    def test_additive_change_reopen_replay_and_old_client(self):
        for db in (store.memory(), self.file):
            disk = db is self.file
            existing = db.collection("jobs", Job)
            first = existing.add(self.job, operation="paint")
            second = existing.add(self.job)
            existing.update(second, 1, title="polish")
            third = existing.add(self.job, operation="vanished")
            existing.delete(third, 1)
            old = existing.snapshots()
            sibling = db.collection("other", Job)
            separate = sibling.add(self.job)
            stale = (
                store.sqlite(self.path).collection("jobs", Job) if disk else existing
            )
            observed = stale.get(second)
            expanded = db.collection("jobs", Expanded)
            original = self.path.read_bytes() if disk else None
            plan = expanded.plan_migration()
            self.assertEqual(
                plan,
                store.Migration(
                    ("finished", "note", "public", "minutes", "due", "checked"), 2
                ),
            )
            self.assertNotIn(PRIVATE, repr(plan))
            with self.assertRaisesRegex(ValueError, "plan_migration"):
                expanded.recent()
            if disk:
                self.assertEqual(self.path.read_bytes(), original)
                with self.assertRaisesRegex(ValueError, "backup"):
                    expanded.migrate()
                self.assertFalse(self.copy.exists())
            changed = expanded.migrate(backup=self.copy if disk else None)
            self.assertEqual(changed, plan)
            self.assertEqual(expanded.migrate(), store.Migration((), 0))
            if disk:
                restored = store.sqlite(self.copy).collection("jobs", Job)
                self.assertEqual(restored.snapshots(), old)
                expanded = store.sqlite(self.path).collection("jobs", Expanded)
            expected = Expanded("paint", PRIVATE, WHEN, None)
            self.assertEqual(expanded.get(first), store.Snapshot(first, 1, expected))
            self.assertEqual(
                expanded.get(first).record.started.isoformat(), WHEN.isoformat()
            )
            self.assertEqual(
                [s.id for s in expanded.snapshots().items], [second, first]
            )
            self.assertEqual(sibling.get(separate).record, self.job)
            for attempt in (
                partial(stale.update, second, observed.revision, title="stale"),
                partial(stale.delete, second, observed.revision),
                partial(stale.add, self.job),
            ):
                with self.assertRaisesRegex(ValueError, "schema changed"):
                    attempt()
            self.assertEqual(expanded.get(second).revision, 2)
            self.assertEqual(expanded.get(second).record.title, "polish")
            self.assertEqual(expanded.add(expected, operation="paint"), first)
            with self.assertRaises(store.Conflict):
                expanded.add(expected, operation="vanished")
            self.assertGreater(expanded.add(expected), third)
            self.assertEqual(expanded.update(first, 1, note="dry").revision, 2)

    def test_no_constructor_factory_or_transition_check(self):
        def forbidden(*_):
            self.fail("Migration invoked application code")

        @dataclass(frozen=True)
        class WithNotes(Job):
            note: str = "draft"

            def __post_init__(self):
                forbidden()

        db = store.memory()
        i = db.collection("jobs", Job).add(self.job)
        notes = db.collection("jobs", WithNotes, check_update=forbidden)
        self.assertEqual(notes.migrate().fields, ("note",))
        self.assertEqual(notes.get(i).record.note, "draft")
        for kind, default in (
            (str, field()),
            (str, field(default_factory=forbidden)),
            (str | None, field(default_factory=forbidden)),
            (str | None, field(init=False)),
            (bool, 1),
            (float, float("inf")),
            (str, None),
            (datetime, WHEN.replace(tzinfo=None)),
        ):
            model = make_dataclass(
                "Next",
                [("extra", kind, default)],
                bases=(WithNotes,),
                frozen=True,
                kw_only=True,
            )
            invalid = db.collection("jobs", model)
            for method in (invalid.plan_migration, invalid.migrate):
                with self.assertRaises(ValueError):
                    method()
        self.assertEqual(notes.get(i).record.note, "draft")

    def test_missing_and_incompatible_do_not_create_or_replace(self):
        target = self.file.collection("jobs", Expanded)
        for attempt in (
            target.plan_migration,
            lambda: target.migrate(backup=self.copy),
        ):
            with self.assertRaisesRegex(ValueError, "existing collection"):
                attempt()
        self.assertFalse(self.path.exists())
        previous = self.file.collection("jobs", Job)
        previous.add(self.job)
        for changed in (
            [("title", str), ("_shelf", str)],
            [("new_title", str), ("_shelf", str), ("started", datetime)],
            [("title", str | None), ("_shelf", str), ("started", datetime)],
            [("title", int), ("_shelf", str), ("started", datetime)],
        ):
            model = make_dataclass("Wrong", changed)
            collection = self.file.collection("jobs", model)
            with self.assertRaisesRegex(ValueError, "Only field additions"):
                collection.migrate(backup=self.copy)
        self.assertFalse(self.copy.exists())
        self.assertEqual(previous.get(1).record, self.job)
        self.copy.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            target.migrate(backup=self.copy)
        self.assertEqual(self.copy.read_bytes(), b"existing")
        with self.assertRaisesRegex(ValueError, "sidecar"):
            target.migrate(backup=str(self.path) + "-wal")
        self.assertEqual(previous.get(1).record, self.job)

    def test_corrupt_hidden_or_duplicate_fields_rollback_without_disclosure(self):
        old = self.file.collection("jobs", Job)
        old.add(self.job)
        old.add(self.job)
        new = self.file.collection("jobs", Expanded)
        with closing(sqlite3.connect(self.path)) as db:
            (original,) = db.execute(
                "SELECT payload FROM hug_records WHERE id=2"
            ).fetchone()
            for i, payload in enumerate(
                (
                    PRIVATE,
                    original[:-1] + ', "note": "x"}',
                    original[:-1] + ', "title": "x"}',
                    original.replace(WHEN.isoformat(), "invalid"),
                    json.dumps({"title": "missing"}),
                )
            ):
                with db:
                    db.execute(
                        "UPDATE hug_records SET payload=? WHERE id=2", (payload,)
                    )
                with self.assertRaisesRegex(
                    ValueError, "Invalid stored record"
                ) as caught:
                    new.migrate(backup=self.path.parent / f"before-{i}.db")
                self.assertNotIn(PRIVATE, str(caught.exception))
                self.assertEqual(old.get(1).record, self.job)
                self.assertEqual(
                    db.execute("SELECT payload FROM hug_records WHERE id=2").fetchone(),
                    (payload,),
                )

    def test_trigger_ignores_or_collateral_changes_roll_back(self):
        old = self.file.collection("jobs", Job)
        old.add(self.job)
        other = self.file.collection("other", Job)
        i = other.add(self.job)
        for number, trigger in enumerate(
            (
                "BEFORE UPDATE ON hug_records BEGIN SELECT RAISE(IGNORE); END",
                "BEFORE UPDATE ON hug_collections BEGIN SELECT RAISE(IGNORE); END",
                "AFTER UPDATE ON hug_records BEGIN DELETE FROM hug_records WHERE collection='other'; END",
            )
        ):
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("DROP TRIGGER IF EXISTS stop")
                db.execute(f"CREATE TRIGGER stop {trigger}")
            with self.assertRaisesRegex(ValueError, "planned migration"):
                self.file.collection("jobs", Expanded).migrate(
                    backup=self.copy.with_suffix(f".{number}")
                )
            self.assertEqual(old.get(1).record, self.job)
            self.assertEqual(other.get(i).record, self.job)

    def test_concurrent_migrations_only_apply_once_and_recheck_the_plan(self):
        original = self.file.collection("jobs", Job)
        first = original.add(self.job)
        target = self.file.collection("jobs", Expanded)
        self.assertEqual(target.plan_migration().records, 1)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("PRAGMA journal_mode=WAL")
            (payload,) = conn.execute(
                "SELECT payload FROM hug_records WHERE id=?", (first,)
            ).fetchone()
            conn.executemany(
                "INSERT INTO hug_records(collection,payload) VALUES('jobs',?)",
                [(payload,)] * 201,
            )
        wait = Barrier(2)

        def migrate():
            wait.wait(timeout=5)
            return target.migrate(backup=self.copy)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(migrate) for _ in range(2)]
            self.assertEqual(
                sorted(f.result(timeout=10).records for f in results), [0, 202]
            )
        self.assertEqual(
            store.sqlite(self.copy).collection("jobs", Job).get(202).record, self.job
        )
        self.assertEqual(target.get(202).record.finished, None)
        self.assertEqual(target.get(101).revision, 1)

    def test_commit_denial_and_missing_metadata(self):
        old = self.file.collection("jobs", Job)
        i = old.add(self.job)
        upgraded = self.file.collection("jobs", Expanded)
        connect = sqlite3.connect

        def refuse(action, operation, *unused):
            if action == sqlite3.SQLITE_TRANSACTION and operation == "COMMIT":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        def failing(path, **kwargs):
            db = connect(path, **kwargs)
            if str(path).endswith("?mode=rw"):
                db.set_authorizer(refuse)
            return db

        with (
            patch.object(sqlite3, "connect", failing),
            self.assertRaises(sqlite3.DatabaseError),
        ):
            upgraded.migrate(backup=self.copy)
        self.assertEqual(old.get(i).record, self.job)
        self.assertEqual(
            store.sqlite(self.copy).collection("jobs", Job).get(i).record, self.job
        )
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM hug_collections")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            upgraded.plan_migration()


if __name__ == "__main__":
    unittest.main()

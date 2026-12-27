"""Correction, stale clients and recovery using only fictional workshop data."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from hug import store

WHEN = datetime(2026, 8, 2, 1, tzinfo=timezone(timedelta(hours=2)))
PRIVATE = "fictional-secret-marker"


@dataclass(frozen=True, slots=True)
class Entry:
    category: str
    occurred: datetime = WHEN
    quantity: int = 1
    note: str | None = None
    due: date | None = None
    _owner: str = PRIVATE


class Corrections(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "log.db"

    def stores(self):
        yield store.memory()
        yield store.sqlite(self.path)

    def test_identity_scope_defaults_and_local_date(self):
        for db in self.stores():
            log = db.collection("log", Entry)
            other = db.collection("other", Entry)
            day = date(2026, 9, 2)
            first = log.add(Entry("oil", due=day))
            second = log.add(Entry("sand", quantity=3))
            third = other.add(Entry("oil"))
            self.assertNotIn(PRIVATE, repr(log.get(first)))
            self.assertEqual(log.get(first).record.due, day)
            unchanged = log.get(second), other.get(third)
            corrected = log.update(first, 1, note="blue", quantity=0)
            self.assertEqual(corrected.record, Entry("oil", WHEN, 0, "blue", day))
            self.assertEqual((corrected.id, corrected.revision), (first, 2))
            self.assertEqual(log.snapshots().items, (unchanged[0], corrected))
            self.assertEqual(
                log.get(first).record.occurred.isoformat(), WHEN.isoformat()
            )
            with self.assertRaises(store.Conflict):
                log.update(third, 1, note="cross-log")
            with self.assertRaises(store.Conflict):
                log.update(first, 1, note="stale")
            with self.assertRaises(store.Conflict):
                log.delete(first, 1)
            self.assertEqual(unchanged, (log.get(second), other.get(third)))
            self.assertEqual(log.get(first), corrected)
        reopened = store.sqlite(self.path)
        self.assertEqual(
            reopened.collection("log", Entry).snapshots().items,
            (unchanged[0], corrected),
        )
        self.assertEqual(reopened.collection("other", Entry).get(third), unchanged[1])

    def test_missing_and_invalid_corrections_do_not_create_a_database(self):
        for db in self.stores():
            log = db.collection("log", Entry)
            with self.assertRaises(store.Conflict):
                log.get(1)
            with self.assertRaises(store.Conflict):
                log.delete(1, 1)
            with self.assertRaises(store.Conflict):
                log.update(1, 1, note="missing")
            for bad in (0, -1, 2**63, True, "1", 1.5):
                with self.assertRaises(ValueError):
                    log.update(1, bad, note="bad revision")
                with self.assertRaises(ValueError):
                    log.delete(bad, 1)
        self.assertFalse(self.path.exists())

    def test_bad_values_and_mutations_leave_the_record_alone(self):
        for db in self.stores():
            log = db.collection("log", Entry)
            saved = log.get(log.add(Entry("oil")))
            for changes in (
                {},
                {"occurred": WHEN.replace(tzinfo=None)},
                {"due": WHEN},
                {"missing": PRIVATE},
                {"quantity": True},
                {"category": None},
            ):
                with (
                    self.subTest(changes=tuple(changes)),
                    self.assertRaises(ValueError) as error,
                ):
                    log.update(saved.id, saved.revision, **changes)
                self.assertNotIn(PRIVATE, str(error.exception))
            self.assertEqual(log.get(saved.id), saved)

    def test_transition_checks_once_under_lock_and_aborts_on_failure(self):
        for db in self.stores():
            calls = []
            allowed = set()

            def validate(old, new, calls=calls, allowed=allowed):
                calls.append((old, new))
                if old._owner not in allowed:
                    raise PermissionError
                if new.quantity < old.quantity:
                    raise ValueError("Cannot reduce quantity")

            log = db.collection("log", Entry, check_update=validate)
            saved = log.get(log.add(Entry("oil")))
            self.assertEqual(calls, [])
            with self.assertRaises(PermissionError):
                log.update(saved.id, 1, quantity=2)
            allowed.add(PRIVATE)
            with self.assertRaisesRegex(ValueError, "Cannot reduce"):
                log.update(saved.id, 1, quantity=0)
            self.assertEqual(log.get(saved.id), saved)
            log.update(saved.id, 1, quantity=3)
            with self.assertRaises(store.Conflict):
                log.update(saved.id, 1, quantity=4)
            self.assertEqual([new.quantity for _, new in calls], [2, 0, 3])
            self.assertTrue(all(old == saved.record for old, _ in calls))
            self.assertEqual(log.get(saved.id).record.quantity, 3)

    def test_unexpected_rule_result_fails_closed(self):
        for db in self.stores():
            log = db.collection("log", Entry, check_update=lambda old, new: False)
            saved = log.get(log.add(Entry("oil")))
            with self.assertRaises(TypeError):
                log.update(saved.id, 1, note="bad")
            self.assertEqual(log.get(saved.id), saved)

    def test_race_one_revision_and_recover(self):
        for db in self.stores():
            log = db.collection("log", Entry)
            current = log.get(log.add(Entry("oil")))
            ready = Barrier(2, timeout=10)

            def edit(note, ready=ready, log=log, current=current):
                ready.wait()
                try:
                    return log.update(current.id, current.revision, note=note)
                except store.Conflict:
                    return None

            with ThreadPoolExecutor(max_workers=2) as pool:
                wins = [r for r in pool.map(edit, ("red", "blue")) if r]
            self.assertEqual(len(wins), 1)
            refreshed = log.get(current.id)
            self.assertEqual(refreshed, wins[0])
            recovered = log.update(refreshed.id, refreshed.revision, note="both")
            self.assertEqual(recovered.revision, 3)
            self.assertEqual(log.snapshots().items, (recovered,))

    def test_deleting_latest_does_not_recycle_identity_even_after_restart(self):
        for db in self.stores():
            log = db.collection("log", Entry)
            first = log.add(Entry("oil"))
            latest = log.add(Entry("sand"))
            log.delete(latest, 1)
            self.assertEqual(log.recent().items, (Entry("oil"),))
            with self.assertRaises(store.Conflict):
                log.get(latest)
            with self.assertRaises(store.Conflict):
                log.delete(latest, 1)
            log.delete(first, 1)
            if self.path.exists():
                log = store.sqlite(self.path).collection("log", Entry)
            self.assertGreater(log.add(Entry("wax")), latest)
            with self.assertRaises(store.Conflict):
                log.update(latest, 1, note="old edit")

    def test_filter_before_paging_by_instant_and_category(self):
        for db in self.stores():
            log = db.collection("log", Entry)
            hour = timedelta(hours=1)
            first = log.add(Entry("sand"))
            log.add(Entry("oil"))
            last = log.add(Entry("sand", WHEN + hour, note="done"))
            log.add(Entry("sand", WHEN + 2 * hour))
            start = WHEN.astimezone(UTC)
            query = {
                "where": {"category": "sand"},
                "between": {"occurred": (start, start + 2 * hour)},
            }
            page = log.snapshots(limit=1, **query)
            self.assertEqual(page.items, (log.get(last),))
            log.add(Entry("sand"))
            rest = log.snapshots(cursor=page.next_cursor, limit=1, **query)
            self.assertEqual(rest.items, (log.get(first),))
            self.assertIsNone(rest.next_cursor)
            oldest = log.snapshots(limit=1, oldest_first=True, **query)
            self.assertEqual(oldest.items, (log.get(first),))
            self.assertEqual(
                log.snapshots(
                    oldest.next_cursor, limit=1, oldest_first=True, **query
                ).items,
                (log.get(last),),
            )
            self.assertEqual(
                log.recent(where={"note": None, "category": "oil"}).items,
                (Entry("oil"),),
            )
            for invalid in (
                {"where": {"bad": PRIVATE}},
                {"where": {"quantity": True}},
                {"between": {"due": (WHEN, WHEN)}},
                {"oldest_first": 1},
            ):
                with self.assertRaises(ValueError):
                    log.snapshots(**invalid)

    def test_operation_replay_requires_exact_unchanged_record(self):
        for db in self.stores():
            log = db.collection("log", Entry)
            key = "fictional-workshop-1"
            ready = Barrier(2, timeout=10)

            def submit(_, ready=ready, log=log, key=key):
                ready.wait()
                return log.add(Entry("oil"), operation=key)

            with ThreadPoolExecutor(max_workers=2) as pool:
                first, second = pool.map(submit, range(2))
            self.assertEqual(first, second)
            if self.path.exists():
                log = store.sqlite(self.path).collection("log", Entry)
            self.assertEqual(log.add(Entry("oil"), operation=key), first)
            self.assertEqual(log.recent().items, (Entry("oil"),))
            with self.assertRaises(store.Conflict):
                log.add(Entry("wax"), operation=key)
            self.assertNotEqual(
                db.collection("other", Entry).add(Entry("oil"), operation=key), first
            )
            log.update(first, 1, note="changed")
            with self.assertRaises(store.Conflict):
                log.add(Entry("oil"), operation=key)
            log.delete(first, 2)
            with self.assertRaises(store.Conflict):
                log.add(Entry("oil"), operation=key)
            self.assertEqual(log.recent().items, ())
            for bad in ("", 1, "a" * 129):
                with self.assertRaises(ValueError):
                    log.add(Entry("oil"), operation=bad)

    def test_ignored_update_and_unrelated_trigger_write_abort(self):
        log = store.sqlite(self.path).collection("log", Entry)
        log.add(Entry("oil"))
        log.add(Entry("wax"))
        original = log.snapshots()
        for action in (
            "SELECT RAISE(IGNORE)",
            "UPDATE hug_records SET payload='damaged' WHERE id=2",
        ):
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("DROP TRIGGER IF EXISTS refuse")
                db.execute(
                    f"CREATE TRIGGER refuse BEFORE UPDATE ON hug_records WHEN OLD.id=1 "
                    f"BEGIN {action}; END"
                )
            with self.assertRaisesRegex(ValueError, "exactly one"):
                log.update(1, 1, note="changed")
            with self.assertRaisesRegex(ValueError, "exactly one"):
                log.delete(1, 1)
            self.assertEqual(log.snapshots(), original)

    def test_operation_and_append_are_atomic(self):
        log = store.sqlite(self.path).collection("log", Entry)
        log.add(Entry("oil"), operation="first")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TRIGGER refuse BEFORE INSERT ON hug_records "
                "BEGIN SELECT RAISE(IGNORE); END"
            )
        with self.assertRaisesRegex(ValueError, "did not insert"):
            log.add(Entry("wax"), operation="second")
        self.assertEqual(log.recent().items, (Entry("oil"),))

    def test_rolled_back_commit_and_failed_reader_do_not_repeat_the_write(self):
        checked = []
        log = store.sqlite(self.path).collection(
            "log", Entry, check_update=lambda old, new: checked.append(new)
        )
        saved = log.get(log.add(Entry("oil")))
        connect = sqlite3.connect

        def refuse(action, operation, *unused):
            if action == sqlite3.SQLITE_TRANSACTION and operation == "COMMIT":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        def failing(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_authorizer(refuse)
            return db

        with (
            patch.object(sqlite3, "connect", failing),
            self.assertRaises(sqlite3.DatabaseError),
        ):
            log.update(saved.id, 1, quantity=2)
        self.assertEqual(checked, [Entry("oil", quantity=2)])
        self.assertEqual(log.get(saved.id), saved)
        success = log.update(saved.id, 1, quantity=3)
        with (
            patch.object(sqlite3, "connect", side_effect=sqlite3.OperationalError),
            self.assertRaises(sqlite3.OperationalError),
        ):
            log.recent()
        self.assertEqual(len(checked), 2)
        self.assertEqual(
            store.sqlite(self.path).collection("log", Entry).get(saved.id), success
        )

    def test_legacy_schema_upgrades_atomically_and_survives_process_restart(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TABLE hug_collections (name TEXT PRIMARY KEY, definition TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE hug_records (id INTEGER PRIMARY KEY, collection TEXT NOT NULL, payload TEXT NOT NULL)"
            )
            db.execute(
                "INSERT INTO hug_collections VALUES ('notes', ?)",
                (json.dumps({"text": "str"}),),
            )
            db.execute(
                "INSERT INTO hug_records VALUES (42, 'notes', ?)",
                (json.dumps({"text": "blue"}),),
            )

        @dataclass
        class Note:
            text: str

        def deny(old, new):
            raise PermissionError

        notes = store.sqlite(self.path).collection("notes", Note, check_update=deny)
        original = self.path.read_bytes()
        self.assertEqual(notes.get(42).revision, 1)
        self.assertEqual(self.path.read_bytes(), original)
        with self.assertRaises(PermissionError):
            notes.update(42, 1, text="red")
        self.assertEqual(self.path.read_bytes(), original)
        source = """
from dataclasses import dataclass
import sys
sys.path.insert(0, sys.argv[1])
from hug import store

@dataclass
class Note:
    text: str

notes = store.sqlite('log.db').collection("notes", Note)
notes.update(42, 1, text='green')
"""
        subprocess.run(
            [
                sys.executable,
                "-IB",
                "-c",
                source,
                Path(store.__file__).resolve().parents[1],
            ],
            cwd=self.path.parent,
            timeout=10,
            check=True,
        )
        self.assertEqual(notes.get(42), store.Snapshot(42, 2, Note("green")))
        self.assertEqual(notes.add(Note("blue")), 43)

    def test_backup_keeps_private_fields_and_revision_without_overwriting(self):
        for i, db in enumerate(self.stores()):
            target = self.path.with_name(f"{i}.backup")
            with self.assertRaises(ValueError):
                db.backup(target)
            self.assertFalse(target.exists())
            log = db.collection("log", Entry)
            saved = log.update(log.add(Entry("oil")), 1, note="blue")
            self.assertEqual(db.backup(target), target)
            with self.assertRaises(FileExistsError):
                db.backup(target)
            log.delete(saved.id, 2)
            recovered = store.sqlite(target).collection("log", Entry)
            self.assertEqual(recovered.snapshots().items, (saved,))
            self.assertEqual(recovered.get(saved.id).record._owner, PRIVATE)
            recovered.update(saved.id, 2, note="green")
            self.assertEqual(log.recent().items, ())

    def test_backup_during_another_process_update_shows_only_committed_history(self):
        db = store.sqlite(self.path)
        log = db.collection("log", Entry)
        initial = log.get(log.add(Entry("oil"), operation="workshop-1"))
        other = store.sqlite(self.path.with_name("other.db")).collection("log", Entry)
        same_id = other.get(other.add(Entry("oil")))
        self.assertEqual(initial, same_id)
        # The child's transition check signals after SQL UPDATE and blocks
        # commit until the parent has opened and verified a second database.
        source = """
from pathlib import Path
import sys
sys.path[:0] = sys.argv[1:3]
from test_store_edits import Entry
from hug import store

def pending(old, new):
    Path("updated").touch()
    if input() != "commit":
        raise RuntimeError("cancelled")

log = store.sqlite("log.db").collection("log", Entry, check_update=pending)
log.update(1, 1, note="green")
"""
        from time import monotonic, sleep

        command = [
            sys.executable,
            "-IB",
            "-c",
            source,
            Path(store.__file__).resolve().parents[1],
            Path(__file__).parent,
        ]
        with subprocess.Popen(
            command, cwd=self.path.parent, stdin=subprocess.PIPE
        ) as child:
            try:
                deadline = monotonic() + 10
                while not self.path.with_name("updated").exists():
                    self.assertIsNone(child.poll())
                    self.assertLess(monotonic(), deadline)
                    sleep(0.01)
                path = db.backup(self.path.with_name("during.db"))
                restored = store.sqlite(path).collection("log", Entry)
                self.assertEqual(restored.get(initial.id), initial)
                self.assertEqual(
                    restored.add(Entry("oil"), operation="workshop-1"), initial.id
                )
                child.communicate(b"commit\n", timeout=10)
                self.assertEqual(child.returncode, 0)
            finally:
                if child.poll() is None:
                    child.kill()
        with self.assertRaises(store.Conflict):
            log.update(initial.id, initial.revision, note="blue")
        self.assertEqual(log.get(initial.id).record.note, "green")
        self.assertEqual(other.get(initial.id), same_id)
        self.assertEqual(restored.get(initial.id), initial)

    def test_repeated_wall_time_matches_instants(self):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            zone = ZoneInfo("America/New_York")
        except ZoneInfoNotFoundError:
            self.skipTest("No local zone data")
        first = datetime(2026, 11, 1, 1, tzinfo=zone)
        second = first.replace(fold=1)
        log = store.memory().collection("log", Entry)
        log.add(Entry("cut", first))
        log.add(Entry("sand", second))
        log.add(Entry("late", first.replace(minute=59)))
        page = log.recent(limit=1, order_by="occurred")
        self.assertEqual(page.items[0].category, "sand")
        following = log.recent(page.next_cursor, order_by="occurred")
        self.assertEqual([item.category for item in following.items], ["late", "cut"])
        selected = log.recent(where={"occurred": second})
        self.assertEqual([item.category for item in selected.items], ["sand"])
        earlier = log.recent(between={"occurred": (first, second)})
        self.assertEqual([item.category for item in earlier.items], ["late", "cut"])

    def test_backup_does_not_reuse_stale_sqlite_sidecars(self):
        db = store.sqlite(self.path)
        db.collection("log", Entry).add(Entry("cut"))
        for suffix in ("-wal", "-shm", "-journal"):
            target = self.path.with_name("backup" + suffix + ".db")
            sidecar = Path(str(target) + suffix)
            sidecar.write_text("untouched")
            with self.assertRaises(FileExistsError):
                db.backup(target)
            self.assertFalse(target.exists())
            self.assertEqual(sidecar.read_text(), "untouched")

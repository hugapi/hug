"""Use only temporary stores and matching declarations from the installed wheel."""

import json
import os
import sqlite3
import unittest
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

import hug
from hug import store


@dataclass
class Project:
    title: str
    _owner: str
    retired: bool = False


class Verify(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "workshop.db"
        self.dest = self.root / "copy.db"
        self.db = store.sqlite(self.path)
        self.projects = self.db.collection("projects", Project)
        self.project = Project("Cabinet", "Jo")
        self.id = self.projects.add(self.project, operation="add-cabinet")

    def test_standalone_commit_from_live_wal_with_receipts_and_reserved_ids(self):
        with closing(sqlite3.connect(self.path)) as writer:
            self.assertEqual(
                writer.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",)
            )
            writer.execute("SELECT count(*) FROM hug_records").fetchone()
            latest = self.projects.update(self.id, 1, title="Bench")
            removed = self.projects.add(self.project, operation="removed")
            self.projects.delete(removed, 1)
            self.assertGreater(Path(str(self.path) + "-wal").stat().st_size, 0)
            writer.execute(
                "UPDATE hug_records SET payload='uncommitted' WHERE id=?", (self.id,)
            )
            self.assertEqual(self.db.verify(self.projects), {"projects": 1})
            self.db.backup(self.dest, verify=[self.projects])
            self.assertEqual(writer.execute("PRAGMA journal_mode").fetchone(), ("wal",))
            writer.rollback()
        if os.name != "nt":
            self.assertEqual(self.dest.stat().st_mode & 0o077, 0)
        frozen = self.dest.read_bytes()
        archive = store.sqlite(self.dest)
        self.assertEqual(archive.verify(self.projects), {"projects": 1})
        moved = self.root / "New place"
        moved.mkdir()
        copy = archive.backup(moved / "workshop.db", verify=(self.projects,))
        self.assertEqual(self.dest.read_bytes(), frozen)
        for suffix in ("-wal", "-shm", "-journal"):
            self.assertFalse(Path(str(self.dest) + suffix).exists())
        restored = store.sqlite(copy).collection("projects", Project)
        self.assertEqual(restored.get(self.id), latest)
        with self.assertRaises(store.Conflict):
            restored.update(self.id, 1, title="Stale")
        for key in ("add-cabinet", "removed"):
            with self.assertRaises(store.Conflict):
                restored.add(self.project, operation=key)
        self.assertGreater(restored.add(self.project), removed)
        self.assertEqual(self.projects.snapshots().items, (latest,))
        export = moved / "report.json"
        self.assertEqual(restored.export_json(export, columns=["title"]), 2)
        self.assertEqual(
            json.loads(export.read_text()), [{"title": "Bench"}, {"title": "Cabinet"}]
        )
        with self.assertRaises(FileExistsError):
            archive.backup(copy, verify=(self.projects,))
        self.assertEqual(restored.count(), 2)

    def test_check_all_stored_declarations_without_opening_their_database(self):
        seen = []

        def check(title):
            seen.append(title)
            return True

        @hug.require(check, field="title", message="Choose a title.")
        @dataclass
        class Other:
            title: str
            _owner: str
            retired: bool = False

            def __post_init__(self):
                seen.append("constructed")

        unused = self.root / "absent.db"
        witness = store.sqlite(unused).collection("projects", Other)
        self.assertEqual(self.db.verify(witness), {"projects": 1})
        self.db.backup(self.dest, verify=(witness,))
        self.assertFalse(unused.exists())
        self.assertFalse(seen)
        extra = self.db.collection("spare", Project)
        row = extra.add(self.project)
        extra.delete(row, 1)
        for missing in ((), (witness,), (extra,), (witness, witness)):
            with self.assertRaises(ValueError):
                self.db.verify(*missing)
        self.assertEqual(self.db.verify(witness, extra), {"projects": 1, "spare": 0})
        with self.assertRaises(ValueError):
            store.sqlite(unused).verify(witness)
        self.assertFalse(unused.exists())
        with self.assertRaises(ValueError):
            self.db.backup(unused, verify=[])
        self.assertFalse(unused.exists())
        with self.db.transaction(), self.assertRaises(RuntimeError):
            self.db.verify(witness, extra)

    def test_verified_backups_refuse_incompatible_or_damaged_rows_without_publication(
        self,
    ):
        @dataclass
        class Later(Project):
            size: int = 0

        newer = self.db.collection("projects", Later)
        with self.assertRaisesRegex(ValueError, "matching code"):
            self.db.backup(self.dest, verify=(newer,))
        self.assertFalse(self.dest.exists())
        # SQLite's physical integrity check cannot detect a misspelled field,
        # an invalid reservation, or a damaged application receipt.
        for assignment in (
            "payload='fictional-private'",
            "payload=CAST('fictional-private' || X'FF' AS TEXT)",
            "collection=''",
            "revision=0",
            "operation='fictional-private'",
            "collection='fictional-private'",
        ):
            with (
                self.subTest(assignment=assignment),
                closing(sqlite3.connect(self.path)) as connection,
            ):
                previous = connection.execute("SELECT * FROM hug_records").fetchone()
                connection.execute(f"UPDATE hug_records SET {assignment}")
                connection.commit()
                self.assertEqual(
                    connection.execute("PRAGMA integrity_check").fetchone(), ("ok",)
                )
                before = self.path.read_bytes()
                with self.assertRaises(ValueError) as original_error:
                    self.db.verify(self.projects)
                self.assertNotIn("fictional-private", str(original_error.exception))
                with self.assertRaises(ValueError) as error:
                    self.db.backup(self.dest, verify=(self.projects,))
                self.assertNotIn("fictional-private", str(error.exception))
                self.assertFalse(self.dest.exists())
                self.assertEqual(self.path.read_bytes(), before)
                connection.execute(
                    "INSERT OR REPLACE INTO hug_records VALUES (?,?,?,?,?)",
                    previous,
                )
                connection.commit()

    def test_duplicate_receipts_and_destination_sidecars_block_publication(self):
        sidecar = Path(str(self.dest) + "-wal")
        sidecar.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self.db.backup(self.dest, verify=(self.projects,))
        self.assertEqual(sidecar.read_bytes(), b"keep")
        self.assertFalse(self.dest.exists())
        self.projects.add(self.project, operation="another")
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("DROP INDEX hug_operation")
            connection.execute(
                "UPDATE hug_records SET operation=(SELECT operation FROM hug_records WHERE id=1)"
            )
            connection.commit()
        with self.assertRaisesRegex(ValueError, "Duplicate stored operation"):
            self.db.verify(self.projects)

    def test_restoring_a_legacy_revision_without_an_automatic_schema_edit(self):
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("ALTER TABLE hug_records RENAME TO newer")
            connection.execute(
                "CREATE TABLE hug_records (id INTEGER PRIMARY KEY, collection TEXT NOT NULL, payload TEXT NOT NULL)"
            )
            connection.execute(
                "INSERT INTO hug_records SELECT id,collection,payload FROM newer"
            )
            connection.execute("DROP TABLE newer")
            connection.commit()
        frozen = self.path.read_bytes()
        self.db.backup(self.dest, verify=(self.projects,))
        reopened = store.sqlite(self.dest)
        self.assertEqual(reopened.verify(self.projects), {"projects": 1})
        log = reopened.collection("projects", Project)
        self.assertEqual(log.get(self.id).revision, 1)
        self.assertEqual(log.update(self.id, 1, title="First change").revision, 2)
        self.assertEqual(self.path.read_bytes(), frozen)

    def test_verify_historical_link_in_the_copy_and_catch_missing_or_cross_owner(self):
        reference = hug.Reference(
            self.projects, label="title", owner="_owner", archived="retired"
        )

        @dataclass
        class Visit:
            project: Annotated[int, reference]
            _member: str

        visits = self.db.collection("visits", Visit, reference_owner="_member")
        visits.add(Visit(self.id, "Jo"))
        self.projects.update(self.id, 1, retired=True)
        witnesses = (self.projects, visits)
        self.db.backup(self.dest, verify=witnesses)
        restored = store.sqlite(self.dest)
        self.assertEqual(restored.verify(*witnesses), {"projects": 1, "visits": 1})
        for bad in (
            {"project": self.id, "_member": "Kim"},
            {"project": 99, "_member": "Jo"},
        ):
            with closing(sqlite3.connect(self.dest)) as connection:
                connection.execute(
                    "UPDATE hug_records SET payload=? WHERE collection='visits'",
                    (json.dumps(bad),),
                )
                connection.commit()
            with self.assertRaisesRegex(ValueError, "reference or owner"):
                restored.verify(*witnesses)
            self.assertEqual(self.db.verify(*witnesses), {"projects": 1, "visits": 1})

"""Crash a disposable SQLite migration with both an unknown and an unsent write."""

import os
import sqlite3
import subprocess
import sys
import unittest
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hug import store, sync


@dataclass
class Entry:
    title: str


@dataclass
class Expanded(Entry):
    checked: bool = False


def interrupt(path, backup):
    connect = sqlite3.connect

    def stop_before_schema_change(sql):
        # The backfill has written real rows, but SQLite hasn't committed.
        if sql.startswith("UPDATE hug_collections SET definition"):
            os._exit(73)

    def instrument(*args, **kwargs):
        db = connect(*args, **kwargs)
        # Force a spill before commit even on a small test database.
        db.execute("PRAGMA cache_size=4")
        db.set_trace_callback(stop_before_schema_change)
        return db

    with patch.object(sqlite3, "connect", instrument):
        store.sqlite(path).collection("local", Expanded).migrate(backup=backup)


class Migration(unittest.TestCase):
    def test_ordinary_reads_never_request_a_writer(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "local.db"
        items = store.sqlite(path).collection("local", Entry)
        key = items.add(Entry("Start"))
        with patch.object(sqlite3, "connect", wraps=sqlite3.connect) as connect:
            self.assertEqual(items.get(key).record, Entry("Start"))
        connect.assert_called_once_with(path.as_uri() + "?mode=ro", uri=True)

    def test_resume_after_process_exit_with_pending_work(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        path = root / "device.db"
        backup = root / "before.db"
        authority = sync.sqlite(root / "server.db").collection("shared", Entry)
        authority.set_members("kiln", ["ari"])
        send = authority.connect("ari")

        def replica(file, record=Entry, subject="ari"):
            return sync.replica(
                file, "shared", record, household="kiln", subject=subject
            )

        database = store.sqlite(path)
        local = database.collection("local", Entry)
        local.add(Entry("Start"))
        key = local.add(Entry("Draft"))
        local.update(key, 1, title="Finished")
        with database.transaction():
            for i in range(64):
                local.add(Entry(str(i) + "x" * 800))
        original = local.snapshots(limit=100)
        device = replica(path)
        lost = device.add(Entry("Glaze"))

        def drop_reply(command):
            send(command)
            raise TimeoutError

        with self.assertRaises(TimeoutError):
            device.sync(drop_reply)
        unsent = device.add(Entry("Fire"))
        queue = device.operations()
        self.assertEqual(set(queue), {lost, unsent})
        self.assertTrue(all(op["state"] == "pending" for op in queue.values()))

        before = path.read_bytes()
        result = subprocess.run(
            [sys.executable, "-IB", __file__, "--interrupt", str(path), str(backup)],
            check=False,
            timeout=15,
        )
        self.assertEqual(result.returncode, 73)
        self.assertTrue(backup.is_file())
        self.assertFalse(path.read_bytes() == before, "No dirty pages spilled to disk")
        # Read the queue first. An intervening write would hide a hot journal.
        self.assertEqual(replica(path).operations(), queue)
        for file in (path, backup):
            self.assertEqual(
                store.sqlite(file).collection("local", Entry).snapshots(limit=100),
                original,
            )
            self.assertEqual(replica(file).operations(), queue)
            self.assertEqual(replica(file, subject="sky").operations(), {})
            with self.assertRaisesRegex(ValueError, "Migrate this replica explicitly"):
                replica(file, Expanded).sync(self.fail)
            self.assertEqual(replica(file).operations(), queue)

        # Cut over only the restored device. Never send from the original.
        restored = root / "restored.db"
        store.sqlite(backup).backup(restored)
        new = store.sqlite(restored).collection("local", Expanded)
        self.assertEqual(
            new.migrate(backup=root / "retry.db").records, len(original.items)
        )
        for old in original.items:
            self.assertEqual(
                new.get(old.id),
                store.Snapshot(old.id, old.revision, Expanded(old.record.title)),
            )
        with self.assertRaisesRegex(ValueError, "plan_migration"):
            store.sqlite(restored).collection("local", Entry).add(Entry("Old client"))

        recovered = replica(restored)
        self.assertEqual(recovered.operations(), queue)
        authority.set_members("kiln", ["sky"])
        with self.assertRaises(PermissionError):
            recovered.sync(send)
        self.assertEqual(replica(restored).operations(), queue)
        authority.set_members("kiln", ["ari"])
        recovered.sync(send)
        again = replica(restored)
        self.assertEqual(
            sorted(
                (item.id, item.revision, item.record.title)
                for item in again.snapshots().items
            ),
            [(1, 1, "Glaze"), (2, 1, "Fire")],
        )
        self.assertEqual(
            {
                token: (op["state"], op["id"])
                for token, op in again.operations().items()
            },
            {lost: ("confirmed", 1), unsent: ("confirmed", 2)},
        )
        self.assertEqual(replica(backup).operations(), queue)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--interrupt":
        interrupt(*sys.argv[2:])
    else:
        unittest.main()

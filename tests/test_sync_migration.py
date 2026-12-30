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
        db.set_trace_callback(stop_before_schema_change)
        return db

    with patch.object(sqlite3, "connect", instrument):
        store.sqlite(path).collection("local", Expanded).migrate(backup=backup)


class Migration(unittest.TestCase):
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

        local = store.sqlite(path).collection("local", Entry)
        local.add(Entry("Start"))
        key = local.add(Entry("Draft"))
        local.update(key, 1, title="Finished")
        original = local.snapshots()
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

        result = subprocess.run(
            [sys.executable, "-IB", __file__, "--interrupt", str(path), str(backup)],
            check=False,
            timeout=15,
        )
        self.assertEqual(result.returncode, 73)
        self.assertTrue(backup.is_file())
        for file in (path, backup):
            self.assertEqual(
                store.sqlite(file).collection("local", Entry).snapshots(), original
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
        self.assertEqual(new.migrate(backup=root / "retry.db").records, 2)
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

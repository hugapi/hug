"""Check the isolated writer lock control and archived default SQLite runs."""

import gzip
import json
import os
import runpy
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
DRIVER = runpy.run_path(str(ROOT / "benchmarks/storage_lock.py"))
BASE = DRIVER["BASE"]
Item = DRIVER["Item"]


class LocalLock(unittest.TestCase):
    def test_reject_overlapping_transactions(self):
        rows = []
        for i in range(2):
            rows.append(
                {
                    "ticket": i,
                    "start": 0,
                    "waiting": 1,
                    "granted": 2,
                    "begin": 3,
                    "acquired": 4,
                    "exit": 5,
                    "committed": 6,
                    "close": 7,
                    "closed": 8,
                    "end": 9,
                }
            )
        run = {
            "rows": rows,
            "elapsed_ns": 9,
            "committed": 2,
            "strategy": "shared",
            "settings": {
                "journal_mode": "delete",
                "busy_timeout": 5000,
                "synchronous": 2,
                "wal_autocheckpoint": 1000,
            },
            "metrics": BASE["metrics"](rows),
        }
        with self.assertRaisesRegex(ValueError, "crossed"):
            DRIVER["check"](run)
        run["strategy"] = "direct"
        DRIVER["check"](run)
        rows[0]["ticket"] = 1
        with self.assertRaisesRegex(ValueError, "submission"):
            DRIVER["check"](run)

    def test_recompute_archive(self):
        path = ROOT / "benchmarks/results/linux-storage-lock.json.gz"
        if not path.exists():
            self.skipTest("Raw measurements are omitted from source distributions")
        report = json.loads(gzip.decompress(path.read_bytes()))
        self.assertCountEqual(
            [(r["strategy"], r["writers"], r["committed"]) for r in report["runs"]],
            [
                (strategy, w, n)
                for strategy in ("direct", "shared")
                for w, n in ((1, 16), (16, 16), (16, 64))
            ]
            * 4,
        )
        for run in report["runs"]:
            self.assertEqual(run["summary"], DRIVER["check"](run))
        self.assertEqual(
            [entry["strategy"] for entry in report["timeouts"]],
            ["direct", "naive", "shared"],
        )
        for case in report["timeouts"]:
            self.assertEqual(len(case["failed"]), 2)
            self.assertEqual(
                sum(f["native"] for f in case["failed"]),
                1 if case["strategy"] == "shared" else 2,
            )
            self.assertTrue(all(f["ns"] >= 4_900_000_000 for f in case["failed"]))
            self.assertEqual(
                max(f["ns"] for f in case["failed"]) > 9_000_000_000,
                case["strategy"] == "naive",
            )
            self.assertLess(
                case["independent_ns"], min(f["ns"] for f in case["failed"])
            )

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_STORAGE_LOCK") == "1", "installed SQLite experiment"
    )
    def test_two_stores_one_file_and_refusal_recovery(self):
        from hug import store

        def connect(filename, **kwargs):
            if kwargs.get("uri"):
                return BASE["CONNECT"](filename, **kwargs)
            return BASE["CONNECT"](filename, factory=DRIVER["PROBE"])

        with tempfile.TemporaryDirectory() as tmp, DRIVER["variant"](store, "shared"):
            path = Path(tmp) / "events.sqlite3"
            stores = [store.sqlite(path) for _ in range(2)]
            self.assertIsNot(stores[0].mutex, stores[1].mutex)
            collections = [s.collection("events", Item) for s in stores]
            start = Barrier(16)

            def write(ticket):
                DRIVER["CURRENT"].row = {"ticket": ticket}
                start.wait(timeout=5)
                return collections[ticket % 2].add(Item(ticket))

            with (
                patch.object(sqlite3, "connect", connect),
                ThreadPoolExecutor(16) as pool,
            ):
                ids = list(pool.map(write, range(16)))
            self.assertEqual(sorted(ids), list(range(1, 17)))
            with closing(sqlite3.connect(path)) as db:
                db.execute(
                    "CREATE TRIGGER refusal BEFORE INSERT ON hug_records BEGIN SELECT RAISE(IGNORE); END"
                )
            DRIVER["CURRENT"].row = {"ticket": 16}
            with (
                patch.object(sqlite3, "connect", connect),
                self.assertRaises(ValueError),
            ):
                collections[0].add(Item(16))
            self.assertFalse(stores[0].mutex.locked())
            with closing(sqlite3.connect(path)) as db:
                db.execute("DROP TRIGGER refusal")
            with patch.object(sqlite3, "connect", connect):
                collections[0].add(Item(17))
            records = store.sqlite(path).collection("events", Item).recent().items
            self.assertEqual(sorted(r.ticket for r in records), [*range(16), 17])

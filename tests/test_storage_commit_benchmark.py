"""Audit storage control evidence without requiring a Hug installation."""

import gzip
import json
import runpy
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVER = runpy.run_path(str(ROOT / "benchmarks/storage_commit.py"))


class StorageCommit(unittest.TestCase):
    def test_existing_file_never_touched(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "existing.sqlite3"
            path.write_bytes(b"unchanged")
            with self.assertRaises(ValueError):
                DRIVER["prepare"](path, "wal")
            self.assertEqual(path.read_bytes(), b"unchanged")

    def test_duplicate_submission_cannot_replace_a_missing_ticket(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE hug_records (collection TEXT, payload TEXT)")
            for ticket in (-1, 0, 0):
                payload = {"_email": "writer@example.invalid", "text": str(ticket)}
                db.execute(
                    "INSERT INTO hug_records VALUES ('posts', ?)",
                    (json.dumps(payload),),
                )
            with self.assertRaises(ValueError):
                DRIVER["audit"](db, 2)

    def test_lock_wait_commit_and_close_are_distinct(self):
        row = {
            "start": 0,
            "begin": 1,
            "acquired": 8,
            "exit": 9,
            "committed": 12,
            "close": 13,
            "closed": 15,
            "end": 16,
        }
        result = DRIVER["metrics"]([row])
        self.assertEqual(result["begin"]["p50_ms"], 7 / 1e6)
        self.assertEqual(result["commit"]["p50_ms"], 3 / 1e6)
        self.assertEqual(result["close"]["p50_ms"], 2 / 1e6)
        with self.assertRaises(ValueError):
            DRIVER["metrics"]([row | {"acquired": 11}])

    def test_archived_trials(self):
        archive = ROOT / "benchmarks/results/linux-storage-commit.json.gz"
        if not archive.exists():
            self.skipTest("Raw measurements are omitted from source distributions")
        runs = json.loads(gzip.decompress(archive.read_bytes()))["runs"]
        self.assertCountEqual(
            [(r["mode"], r["writers"]) for r in runs],
            [(mode, writers) for writers in (1, 8) for mode in DRIVER["MODES"]] * 3,
        )
        for run in runs:
            rows = run["rows"]
            self.assertEqual(run["committed"], 128)
            self.assertCountEqual([row["ticket"] for row in rows], range(128))
            self.assertEqual(
                run["settings"]["journal_mode"],
                "delete" if run["mode"] == "default" else "wal",
            )
            self.assertEqual(run["settings"]["synchronous"], 2)
            self.assertEqual(run["idle_close_ns"] > 0, run["mode"] == "wal_idle")
            self.assertEqual(run["metrics"], DRIVER["metrics"](rows))
            self.assertEqual(
                run["elapsed_ns"],
                max(r["end"] for r in rows) - min(r["start"] for r in rows),
            )

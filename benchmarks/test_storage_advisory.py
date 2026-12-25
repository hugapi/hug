"""Check recorded advisory-lock runs and force a local miss on an idle database."""

import gzip
import json
import os
import runpy
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
DRIVER = runpy.run_path(str(HERE / "storage_advisory.py"))


class StorageAdvisory(unittest.TestCase):
    def test_recorded_trials_and_native_busy_handling(self):
        metadata = None
        for label in ("tmpfs", "disk"):
            path = HERE / f"results/linux-storage-advisory-{label}.json.gz"
            report = json.loads(gzip.decompress(path.read_bytes()))
            if metadata:
                self.assertEqual(report["metadata"], metadata)
            metadata = report["metadata"]
            self.assertEqual(metadata["wait_ms"], 250)
            self.assertIs(report["forked"], True)
            self.assertCountEqual(
                [(r["strategy"], r["writers"], r["committed"]) for r in report["runs"]],
                [
                    (strategy, w, c)
                    for strategy in ("direct", "advisory")
                    for w, c in ((1, 16), (16, 16), (16, 64))
                ]
                * 4,
            )
            for run in report["runs"]:
                self.assertEqual(run["summary"], DRIVER["check"](run))
            direct, advisory = report["blocked"]
            self.assertEqual(
                (direct["strategy"], advisory["strategy"]), ("direct", "advisory")
            )
            for case in (direct, advisory):
                self.assertEqual(len(case["failed"]), 2)
                for item in case["failed"]:
                    self.assertIs(item["native"], True)
                    self.assertLess(case["independent_ns"], item["ns"])
            self.assertCountEqual(
                [r["bypass"] for r in advisory["errors"]], [True, False]
            )
            for failure in advisory["errors"]:
                self.assertEqual(
                    (failure["code"], failure["name"]),
                    (sqlite3.SQLITE_BUSY, "SQLITE_BUSY"),
                )
                self.assertLessEqual(
                    failure["remaining_ms"], 4750 if failure["bypass"] else 5000
                )

    def test_malformed_advisory_markers_are_detected(self):
        path = HERE / "results/linux-storage-advisory-tmpfs.json.gz"
        report = json.loads(gzip.decompress(path.read_bytes()))
        sample = next(r for r in report["runs"] if r["strategy"] == "advisory")
        row = sample["rows"][0]
        row["bypass"] = row["granted"]
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            DRIVER["check"](sample)
        del row["granted"]
        with self.assertRaisesRegex(ValueError, "Premature"):
            DRIVER["check"](sample)

    @unittest.skipUnless(
        os.environ.get("HUG_TEST_STORAGE_LOCK") == "1", "installed SQLite experiment"
    )
    def test_miss_still_tries_sqlite_once_and_restores_timeout(self):
        from hug import store

        probe = DRIVER["PROBE"]
        attempts = []
        budgets = []

        class Watched(probe):
            def execute(self, sql, *args):
                if sql == "BEGIN IMMEDIATE":
                    attempts.append(sql)
                    result = super().execute(sql, *args)
                    budgets.append(self.execute("PRAGMA busy_timeout").fetchone()[0])
                    return result
                return super().execute(sql, *args)

        with tempfile.TemporaryDirectory() as tmp, DRIVER["advisory"](store):
            database = store.sqlite(Path(tmp) / "test.sqlite3")
            events = database.collection("events", DRIVER["CONTROL"]["Item"])
            row = DRIVER["CURRENT"].row = {"ticket": 1}
            with (
                database.mutex,
                patch.object(
                    sqlite3,
                    "connect",
                    lambda path: DRIVER["BASE"]["CONNECT"](path, factory=Watched),
                ),
            ):
                events.add(DRIVER["CONTROL"]["Item"](1))
            self.assertIn("bypass", row)
            self.assertEqual(len(attempts), 1)
            self.assertEqual(budgets, [5000])
            self.assertEqual([r.ticket for r in events.recent().items], [1])

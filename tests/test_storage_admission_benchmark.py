"""Exercise admission and replay the storage trial without an installed Hug."""

import gzip
import json
import runpy
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = runpy.run_path(str(ROOT / "benchmarks/storage_admission.py"))
Dispatch = BENCH["Dispatch"]
CAPACITY = BENCH["CAPACITY"]


class StorageAdmission(unittest.TestCase):
    def test_full_queue_refuses_before_invocation_and_recovers(self):
        release = threading.Event()
        running = threading.Event()
        calls = []

        def writer(row):
            calls.append(row["ticket"])
            running.set()
            self.assertTrue(release.wait(5))

        with ThreadPoolExecutor(max_workers=1) as pool:
            dispatch = Dispatch(pool, writer, True)
            try:
                first = dispatch.submit(0)
                self.assertTrue(running.wait(5))
                queued = [dispatch.submit(i) for i in range(1, CAPACITY)]
                self.assertIsNone(dispatch.submit(CAPACITY))
                self.assertEqual(calls, [0])
            finally:
                release.set()
            for future in [first, *queued]:
                future.result(timeout=5)
            dispatch.submit(CAPACITY + 1).result(timeout=5)
        self.assertEqual(calls, [*range(CAPACITY), CAPACITY + 1])
        self.assertEqual(dispatch.pending, 0)

    def test_writer_failure_never_replays_or_holds_a_slot(self):
        calls = []

        def writer(row):
            calls.append(row["ticket"])
            if row["ticket"] == 0:
                raise RuntimeError("failed")

        with ThreadPoolExecutor(max_workers=1) as pool:
            dispatch = Dispatch(pool, writer, True)
            with self.assertRaisesRegex(RuntimeError, "failed"):
                dispatch.submit(0).result(timeout=5)
            self.assertEqual(dispatch.pending, 0)
            dispatch.submit(1).result(timeout=5)
        self.assertEqual(calls, [0, 1])

    def test_detect_reordering_and_wrong_commit_set(self):
        rows = [{"ticket": 0}, {"ticket": 1}]
        for commits in ([1, 0], [0, 0], [0, 1, 2]):
            with self.assertRaisesRegex(ValueError, "commit"):
                BENCH["summarize"](rows, commits, True)

    def test_rejecting_when_space_available_fails_audit(self):
        rows = [
            {"ticket": 0, "decision": 1, "release": 4},
            {"ticket": 1, "decision": 2, "rejected": 3},
        ]
        with self.assertRaisesRegex(ValueError, "admission"):
            BENCH["summarize"](rows, [0], True)

    def test_replay_archive(self):
        archive = ROOT / "benchmarks/results/linux-storage-admission.json.gz"
        if not archive.exists():
            self.skipTest("Raw measurements are omitted from source distributions")
        report = json.loads(gzip.decompress(archive.read_bytes()))
        self.assertEqual(report["metadata"]["capacity"], CAPACITY)
        self.assertEqual(report["metadata"]["rate"], BENCH["RATE"])
        runs = report["runs"]
        self.assertCountEqual(
            [(run["clients"], run["mode"], run["bounded"]) for run in runs],
            [
                (clients, mode, bounded)
                for clients in (1, 8, 0)
                for mode in ("default", "wal", "wal_idle")
                for bounded in (True, False)
            ]
            * 3,
        )
        self.assertTrue(any(run["summary"]["rejected"] for run in runs))
        for run in runs:
            rows = run["rows"]
            self.assertEqual(len(rows), 128)
            self.assertEqual(run["settings"]["synchronous"], 2)
            self.assertEqual(run["idle_close_ns"] > 0, run["mode"] == "wal_idle")
            self.assertEqual(
                run["summary"], BENCH["summarize"](rows, run["commits"], run["bounded"])
            )
            if not run["bounded"] or run["clients"]:
                self.assertEqual(run["summary"]["committed"], 128)
            if not run["clients"]:
                self.assertEqual(
                    [row["due"] for row in rows],
                    [i * 10**9 // BENCH["RATE"] for i in range(128)],
                )

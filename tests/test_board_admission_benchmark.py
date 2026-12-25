"""Exercise FIFO recovery and audit the isolated HTTP board measurements."""

import gzip
import json
import runpy
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = runpy.run_path(str(ROOT / "benchmarks/board_admission.py"))
Admission = BENCH["Admission"]


class BoardAdmission(unittest.TestCase):
    def test_reject_before_writer_and_keep_other_database_available(self):
        gate = Admission(Path("one.sqlite3"), 2)
        other = Admission(Path("two.sqlite3"), 2)
        queued = threading.Event()
        order = []

        def waiter():
            with gate.slot(queued.set) as accepted:
                self.assertTrue(accepted)
                order.append("second")

        with ThreadPoolExecutor(max_workers=1) as pool:
            with (
                self.assertRaises(PermissionError),
                gate.slot(lambda: None) as accepted,
            ):
                self.assertTrue(accepted)
                order.append("first")
                waiting = pool.submit(waiter)
                self.assertTrue(queued.wait(5))
                with gate.slot(
                    lambda: self.fail("Refused submission was admitted")
                ) as accepted:
                    self.assertFalse(accepted)
                with other.slot(lambda: None) as accepted:
                    self.assertTrue(accepted)
                    order.append("other")
                raise PermissionError
            waiting.result(timeout=5)
        self.assertEqual(order, ["first", "other", "second"])
        self.assertFalse(gate.pending)

    def test_failure_entering_does_not_strand_later_calls(self):
        gate = Admission(Path("board.sqlite3"), 1)

        def fail():
            raise RuntimeError("probe failed")

        with self.assertRaises(RuntimeError), gate.slot(fail):
            self.fail("Writer ran after a failed admission")
        with gate.slot(lambda: None) as accepted:
            self.assertTrue(accepted)

    def test_refusal_cannot_replace_confirmed_write(self):
        rows = [[0, 0, 40, "saved"], [1, 0, 10, "busy"]]
        trace = [
            {"ticket": 0, "status": "saved", "turn": 1, "queued": 0, "end": 30},
            {"ticket": 1, "status": "busy"},
        ]
        summarize = BENCH["summarize"]
        self.assertEqual(summarize(rows, trace, [0], 1)["busy"], 1)
        with self.assertRaisesRegex(ValueError, "post set"):
            summarize(rows, trace, [1], 1)
        trace[1]["turn"] = 3
        with self.assertRaisesRegex(ValueError, "entered"):
            summarize(rows, trace, [0], 1)

    def test_raw_trials(self):
        archive = ROOT / "benchmarks/results/linux-board-admission.json.gz"
        if not archive.exists():
            self.skipTest("Raw measurements are omitted from source distributions")
        report = json.loads(gzip.decompress(archive.read_bytes()))
        self.assertEqual(report["metadata"]["rate"], BENCH["RATE"])
        self.assertEqual(
            report["rehearsals"],
            [
                {
                    "mode": mode,
                    "commits": [0, 2],
                    "outcomes": [
                        [0, "saved"],
                        [1, "denied"],
                        [2, "busy"],
                        [2, "saved"],
                    ],
                }
                for mode in ("default", "wal_idle")
            ],
        )
        runs = report["runs"]
        self.assertCountEqual(
            [(r["mode"], r["capacity"]) for r in runs],
            [
                (mode, capacity)
                for mode in ("default", "wal", "wal_idle")
                for capacity in (0, 4)
            ]
            * 3,
        )
        self.assertTrue(any(r["summary"]["busy"] for r in runs))
        for r in runs:
            self.assertEqual(len(r["rows"]), 128)
            self.assertEqual(r["idle_close_ns"] > 0, r["mode"] == "wal_idle")
            self.assertEqual(
                r["summary"],
                BENCH["summarize"](r["rows"], r["trace"], r["commits"], r["capacity"]),
            )
            if not r["capacity"]:
                self.assertEqual(r["summary"]["saved"], 128)

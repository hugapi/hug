"""Check write overlap and exact ticket matching without a live worker."""

import gzip
import json
import runpy
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = runpy.run_path(str(ROOT / "benchmarks/board_overlap.py"))
overlap = BENCH["overlap"]
summarize = BENCH["summarize"]


class Overlap(unittest.TestCase):
    def test_touching_endpoints_are_not_concurrent(self):
        self.assertEqual(
            overlap([(2, 3), (1, 2), (3, 4)]), {"peak": 1, "overlapping": 0}
        )
        self.assertEqual(
            overlap([(0, 7), (1, 2), (2, 5), (2, 4), (7, 8)]),
            {"peak": 3, "overlapping": 4},
        )
        for invalid in [[(0, 0)], [(2, 1)], [(-1, 1)]]:
            with self.assertRaises(ValueError):
                overlap(invalid)

    def setUp(self):
        self.run_data = {
            "rate": 2,
            "seconds": 1,
            "samples": [[0, 600_000_000, "ok"], [0, 20, "ok"]],
            "body_ns": [580_000_000, 19],
            "callbacks": [[0, 0, 1], [1, 1, 2]],
            "commits": [1, 0],
        }

    def test_overlapping_clients_do_not_prove_overlapping_callbacks(self):
        report = summarize(self.run_data)
        self.assertTrue(report["clean"])
        self.assertEqual(report["requests"]["peak"], 2)
        self.assertEqual(report["callbacks"]["peak"], 1)

    def test_equal_counts_do_not_establish_durability(self):
        report = summarize(self.run_data | {"commits": [1, 1]})
        self.assertFalse(report["clean"])
        self.assertEqual(report["duplicate_commits"], 1)
        self.assertEqual(report["acknowledged_missing"], 1)
        self.assertFalse(
            summarize(self.run_data | {"callbacks": [[0, 0, 1], [0, 2, 4]]})["clean"]
        )
        self.run_data["samples"][1][2] = "TimeoutError"
        report = summarize(self.run_data)
        self.assertFalse(report["clean"])
        self.assertEqual(report["unconfirmed_commits"], 1)

    def test_incomplete_evidence_fails(self):
        for changes in [
            {"samples": []},
            {"callbacks": [[2, 2, 4]]},
            {"body_ns": [1, 100]},
        ]:
            with self.assertRaises(ValueError):
                summarize(self.run_data | changes)

    def test_recompute_archived_measurement(self):
        paths = [
            ROOT / "benchmarks/results/linux-board-overlap.json.gz",
            ROOT / "benchmarks/results/linux-board-overlap-disk.json.gz",
        ]
        if not any(p.exists() for p in paths):
            self.skipTest("Raw measurements are omitted from source distributions")
        for path, expected in zip(paths, [6300, 755], strict=True):
            with self.subTest(archive=path.name):
                report = json.loads(gzip.decompress(path.read_bytes()))
                runs = report["runs"]
                self.assertEqual(
                    [r["rate"] for r in runs],
                    [50, 400, 600, 400, 600, 50, 600, 50, 400],
                )
                self.assertEqual(sum(len(r["commits"]) for r in runs), expected)
                for run in runs:
                    self.assertEqual((run["seconds"], run["writers"]), (2, 8))
                    self.assertEqual(run["summary"], summarize(run))
                    confirmed = [
                        i
                        for i, sample in enumerate(run["samples"])
                        if sample is not None
                    ]
                    self.assertTrue(
                        all(run["samples"][i][2] == "ok" for i in confirmed)
                    )
                    self.assertEqual(confirmed, run["commits"])
                    self.assertEqual(
                        confirmed, sorted(ticket for ticket, *_ in run["callbacks"])
                    )
                    audit = run["audit"]
                    self.assertEqual(audit["confirmed"], len(confirmed))
                    self.assertEqual(audit["committed"], len(confirmed))
                    self.assertEqual(
                        audit["unsent"], len(run["samples"]) - len(confirmed)
                    )
                    self.assertEqual(audit["clean"], audit["unsent"] == 0)
                    self.assertEqual(run["summary"]["clean"], audit["clean"])
                self.assertTrue(
                    any(r["summary"]["callbacks"]["peak"] > 1 for r in runs)
                )

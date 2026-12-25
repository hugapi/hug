"""Recompute the local HOPE 315 scorecard from all scheduled samples offline."""

import gzip
import json
import math
import unittest
from collections import Counter
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"


def percentiles(values):
    ordered = sorted(values)
    return {
        f"p{p}_ms": ordered[math.ceil(p * len(ordered) / 100) - 1] / 1e6
        for p, minimum in ((50, 2), (95, 20), (99, 100))
        if len(ordered) >= minimum
    }


class WarmRelease(unittest.TestCase):
    def check_phase(self, phase, seconds):
        samples = phase["samples"]
        self.assertEqual(len(samples), 1000 * seconds)
        counts = Counter("dropped" if row is None else row[2] for row in samples)
        self.assertEqual(phase["outcomes"], counts)
        self.assertGreaterEqual(phase["duration_ns"], seconds * 10**9)
        self.assertAlmostEqual(
            phase["successes_per_second"], counts["ok"] * 1e9 / phase["duration_ns"]
        )
        good = [row[:2] for row in samples if row and row[2] == "ok"]
        self.assertTrue(all(delay >= 0 and elapsed > 0 for delay, elapsed in good))
        self.assertEqual(
            phase["dispatch_delay"], percentiles(delay for delay, _ in good)
        )
        self.assertEqual(phase["request"], percentiles(elapsed for _, elapsed in good))
        self.assertEqual(
            phase["total"], percentiles(delay + elapsed for delay, elapsed in good)
        )
        self.assertGreater(phase["cpu_ms_per_success"], 0)
        self.assertEqual(counts, {"ok": 1000 * seconds})

    def test_archive_has_every_trial_and_reproduces_scheduled_latency(self):
        initial = json.loads(
            gzip.decompress(
                (RESULTS / "linux-release-review-4aed4f11.json.gz").read_bytes()
            )
        )
        expected = initial["reload"]["environment"]
        for kind in ("json", "form"):
            report = RESULTS / f"linux-release-{kind}-4aed4f11.json.gz"
            runs = json.loads(gzip.decompress(report.read_bytes()))
            self.assertEqual([run["pair"] for run in runs], [1, 2, 3, 4, 5])
            for run in runs:
                with self.subTest(kind=kind, pair=run["pair"]):
                    self.assertEqual(run["kind"], kind)
                    env = run["environment"]
                    for key in ("wheel_sha256", "hug_sha256", "fixture_sha256"):
                        self.assertEqual(env[key], expected[key])
                    self.assertEqual(
                        run["options"],
                        {
                            "worker_cpus": [5, 21],
                            "connections": 8,
                            "rate": 1000,
                            "warmup": 10,
                            "seconds": 60,
                            "pairs": 5,
                        },
                    )
                    self.assertEqual(env["affinity"], [4, 20])
                    self.assertEqual(run["recovery"], "ok")
                    self.assertGreater(run["peak_rss_kib"], 0)
                    self.check_phase(run["warm"], 10)
                    self.check_phase(run["fixed"], 60)

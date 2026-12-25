"""Reconcile the archived ramp summaries or audit a complete local raw run."""

import gzip
import hashlib
import json
import os
import runpy
import sys
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "results/linux-capacity-c36c5871"
with (
    patch.object(sys, "path", [p for p in sys.path if Path(p).resolve() != HERE]),
    patch.dict(sys.modules, aiohttp=SimpleNamespace(), psutil=SimpleNamespace()),
):
    score = runpy.run_path(str(HERE / "capacity.py"))["score"]
ranks = runpy.run_path(str(HERE / "test_warm_release.py"))["percentiles"]


class Capacity(unittest.TestCase):
    def test_late_tickets_count_only_correct_answers_over_budget(self):
        rows = [
            None,
            (0, 4_000_000, "wrong_value"),
            (1, 1_999_999, "ok"),
            (500_000, 1_500_001, "ok"),
            (2_000_001, 1, "ok"),
            (0, 2_000_001, "ok"),
        ]
        phase = {"samples": rows}
        self.assertEqual(score(phase), rows)
        self.assertEqual(phase["late"], {"scheduled": 3, "dispatch": 1, "elapsed": 1})

    def check_report(self, report, root=None):
        settings = report["options"]
        runs = report["runs"]
        rates = settings["rates"]
        self.assertTrue(runs)
        self.assertEqual(rates, sorted(set(rates)))
        self.assertEqual([r["rate"] for r in runs], rates[: len(runs)])
        for i, run in enumerate(runs):
            rate = run["rate"]
            stop = run["recovery"] != "ok"
            self.assertRegex(run["samples_sha256"], r"^[a-f0-9]{64}$")
            if root:
                raw = gzip.decompress((root / f"{rate}.json.gz").read_bytes())
                self.assertEqual(hashlib.sha256(raw).hexdigest(), run["samples_sha256"])
                samples = json.loads(raw)
            for key, seconds in (
                ("warm", settings["warmup"]),
                ("fixed", settings["seconds"]),
            ):
                phase = run[key]
                outcomes = phase["outcomes"]
                good = outcomes.get("ok", 0)
                self.assertEqual(sum(outcomes.values()), rate * seconds)
                stop |= good != rate * seconds
                self.assertGreaterEqual(phase["duration_ns"], seconds * 10**9)
                self.assertAlmostEqual(
                    phase["successes_per_second"], good * 1e9 / phase["duration_ns"]
                )
                for name, metric in (
                    ("scheduled", "total"),
                    ("elapsed", "request"),
                    ("dispatch", "dispatch_delay"),
                ):
                    late = phase["late"][name]
                    self.assertTrue(0 <= late <= phase["late"]["scheduled"] <= good)
                    if good >= 100:
                        self.assertEqual(phase[metric]["p99_ms"] > 2, late * 100 > good)
                if root:
                    rows = samples[key]
                    self.assertEqual(
                        outcomes, Counter(r[2] if r else "dropped" for r in rows)
                    )
                    valid = [r for r in rows if r and r[2] == "ok"]
                    self.assertTrue(all(r[0] >= 0 and r[1] > 0 for r in valid))
                    self.assertEqual(phase["total"], ranks(r[0] + r[1] for r in valid))
                    self.assertEqual(
                        phase["dispatch_delay"], ranks(r[0] for r in valid)
                    )
                    self.assertEqual(phase["request"], ranks(r[1] for r in valid))
                    self.assertEqual(
                        phase["late"],
                        {
                            "scheduled": sum(a + b > 2_000_000 for a, b, _ in valid),
                            "dispatch": sum(a > 2_000_000 for a, _, _ in valid),
                            "elapsed": sum(b > 2_000_000 for _, b, _ in valid),
                        },
                    )
            if stop or run["fixed"]["total"]["p99_ms"] > 2:
                self.assertEqual(i, len(runs) - 1)
            elif i == len(runs) - 1:
                self.assertEqual(len(runs), len(rates))

    def test_archived_counts_and_thresholds(self):
        files = sorted(ARCHIVE.glob("*.json"))
        self.assertGreaterEqual(len(files), 2)
        env = json.loads(files[0].read_bytes())["environment"]
        for file in files:
            with self.subTest(report=file.name):
                report = json.loads(file.read_bytes())
                self.assertEqual(report["environment"], env)
                self.assertTrue(
                    set(report["options"]["worker_cpus"]).isdisjoint(env["affinity"])
                )
                self.check_report(report)

    @unittest.skipUnless(
        os.getenv("HUG_CAPACITY_RESULTS"), "set HUG_CAPACITY_RESULTS for raw samples"
    )
    def test_full_ticket_replay(self):
        root = Path(os.environ["HUG_CAPACITY_RESULTS"])
        self.check_report(json.loads((root / "summary.json").read_bytes()), root)

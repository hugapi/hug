"""Reconcile the archived opposite-order disconnect trials and detect edits."""

import runpy
import unittest
from copy import deepcopy
from pathlib import Path

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"
PAIR = [
    BENCHMARKS / "results" / f"linux-retention-disconnected-{mode}.json.gz"
    for mode in ("growing", "bounded")
]


@unittest.skipUnless(any(path.exists() for path in PAIR), "checkout-only raw reports")
class RetentionReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.driver = runpy.run_path(str(BENCHMARKS / "verify_retention.py"))
        cls.first, cls.second = map(cls.driver["read"], PAIR)

    def test_reconcile_240_rounds_and_four_independent_workers(self):
        result = self.driver["verify"](self.first, self.second)
        self.assertEqual(
            result["totals"],
            {
                "offered": 3840,
                "confirmed_by_http": 1920,
                "disconnected": 1920,
                "verified_commits": 3840,
                "quote_refused": 12000,
                "write_refused": 12000,
                "asset_ok": 12000,
            },
        )
        self.assertEqual(len({row["worker"] for row in result["trials"]}), 4)
        self.assertIn("without HTTP confirmation", " ".join(result["cautions"]))

    def test_one_bad_round_or_late_commit_invalidates_the_pair(self):
        for *keys, value, reason in [
            ("trials", 0, "rounds", 0, "audit", "worker", 1, "PID"),
            ("trials", 0, "rounds", 1, "audit", "started", 1, 16, "started"),
            ("trials", 0, "rounds", 0, "audit", "committed", 0, False, "committed"),
            ("trials", 0, "rounds", 3, "audit", "history", [1, 1], "history"),
            ("trials", 0, "rounds", 4, "held", "disconnected", 7, "held"),
            (
                "trials",
                0,
                "rounds",
                5,
                "load",
                "write",
                "outcomes",
                {"ok": 50},
                "write",
            ),
            ("trials", 0, "rounds", 6, "load", "asset", "offered", 49, "asset"),
            ("trials", 0, "rounds", 7, "idle", "threads", 0, "threads"),
            ("trials", 0, "quiet", [], "quiet"),
            ("trials", 0, "after_quiet", "committed", [-1], "committed"),
            ("options", "growing_first", True, "paired options"),
            ("environment", "affinity", [0], "environments"),
            ("sha256", "driver", "0" * 64, "hashes"),
            ("sha256", "package_manifest", "0" * 64, "manifest"),
        ]:
            report = deepcopy(self.second)
            node = report
            for key in keys[:-1]:
                node = node[key]
            node[keys[-1]] = value
            with self.subTest(path=keys), self.assertRaisesRegex(ValueError, reason):
                self.driver["verify"](self.first, report)

    def test_reject_duplicate_json_fields(self):
        with self.assertRaisesRegex(ValueError, "duplicate field"):
            self.driver["unique_keys"]([("ok", 50), ("ok", 51)])

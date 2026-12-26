"""Replay the bounded export workload without importing Hug or starting a worker."""

import gzip
import json
import runpy
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "results/linux-export-load-28.json.gz"
verify = runpy.run_path(str(HERE / "export_load.py"))["verify"]


@unittest.skipUnless(ARCHIVE.exists(), "Requires archived benchmark samples")
class ExportLoad(unittest.TestCase):
    def setUp(self):
        with gzip.open(ARCHIVE) as source:
            report = json.load(source)
        self.options = report["options"]
        self.control, self.export = report["trials"]

    def test_both_workers_reconcile_even_with_reordered_routes(self):
        verify(self.control, self.options)
        self.export["reports"].reverse()
        verify(self.export, self.options)

    def test_lost_confirmation_is_not_a_lost_commit(self):
        self.control["cycles"][0]["audit"]["committed"].pop()
        with self.assertRaisesRegex(ValueError, "handler audit"):
            verify(self.control, self.options)

    def test_wrong_capacity_counter(self):
        self.control["reports"] = [
            row.replace("capacity_refused=10 ", "capacity_refused=9 ")
            for row in self.control["reports"]
        ]
        with self.assertRaisesRegex(ValueError, "terminal outcomes"):
            verify(self.control, self.options)

    def test_export_must_match_counters(self):
        self.export["export"][-1]["unknown_writes"] += 1
        with self.assertRaisesRegex(ValueError, "export parity"):
            verify(self.export, self.options)

    def test_missing_intermediate_report(self):
        self.control["reports"].pop(0)
        with self.assertRaisesRegex(ValueError, "report milestones"):
            verify(self.control, self.options)

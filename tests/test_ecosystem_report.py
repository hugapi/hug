"""Build an offline report without loading Hug or any benchmark targets."""

import argparse
import gzip
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "benchmarks" / "ecosystem"
spec = importlib.util.spec_from_file_location("ecosystem_report", ROOT / "report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


class CompatibilityReport(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.matrix = json.loads(
            gzip.decompress((ROOT / "baseline.json.gz").read_bytes())
        )
        self.library = {
            "inventory": {
                "total": 1,
                "top_level": 1,
                "available": 0,
                "by_kind": {"unavailable": 1},
            },
            "modules": [
                {
                    "name": "absent",
                    "available": False,
                    "kind": "unavailable",
                    "with_stubs": {},
                }
            ],
            "forms_measured": True,
            "totals": {"source_only": {}, "with_stubs": {}},
            "denominators": {},
            "eligibility": {},
            "errors": [],
            "execution": [
                {
                    "module": "math",
                    "name": "math.sqrt",
                    "values": {},
                    "expected": 1,
                    "status": "disabled",
                }
            ],
        }
        self.rendered = {
            "frozen_sha256": "suite",
            **{
                key: {"rows": [{"module": "math", "symbol": "sqrt", "status": status}]}
                for key, status in (("web", "passed"), ("native", "read-only"))
            },
        }

    def save(self, name, value):
        path = self.folder / name
        path.write_text(json.dumps(value))
        return path

    def build(self, label="Historical"):
        return report.generate(
            argparse.Namespace(
                manifest=ROOT / "targets.json",
                before=None,
                matrix=[(label, self.save("matrix", self.matrix))],
                transport=[],
                stdlib=[("Inventory", self.save("library", self.library))],
                rendered=[("Windows", self.save("rendered", self.rendered))],
            )
        )

    def test_historical_matrix_and_distinct_evidence(self):
        page = self.build()
        self.assertEqual(page.count('data-group="packages"'), 54)
        self.assertIn("20 distributions", page)
        self.assertIn("Historical 0 / 54", page)
        self.assertIn("wrapper · cli</th><td>54 / 54", page)
        self.assertIn("Inventory unavailable 0 / 0", page)
        self.assertIn("Inventory · #1 · disabled", page)
        self.assertIn("Windows · native · #1 · read-only", page)
        self.assertIn("Windows · web · #1 · passed", page)
        self.assertNotIn("semantic match", page)
        self.assertNotIn(str(self.folder), page)

    def test_receipts_and_labels_are_inert(self):
        marker = '</pre><script>alert("no")</script>'
        self.matrix["rows"][0]["error"] = marker
        page = self.build(marker)
        self.assertNotIn(marker, page)
        self.assertIn("&lt;script&gt;", page)
        self.assertEqual(page.count("<script>"), 1)
        self.assertIn("script-src 'sha256-", page)

    def test_changed_manifest_or_missing_target(self):
        self.matrix["rows"].pop()
        with self.assertRaisesRegex(ValueError, "differs from manifest"):
            self.build()
        self.matrix["manifest_sha256"] = "other"
        with self.assertRaisesRegex(ValueError, "Wrong manifest"):
            self.build()

    def test_duplicate_target(self):
        self.matrix["rows"].append(self.matrix["rows"][0])
        with self.assertRaisesRegex(ValueError, "Duplicate target"):
            self.build()

    def test_inventory_gap(self):
        self.library["modules"].clear()
        with self.assertRaisesRegex(ValueError, "Incomplete inventory"):
            self.build()

    def test_different_rendered_cases(self):
        self.rendered["native"]["rows"].clear()
        with self.assertRaisesRegex(ValueError, "Different reviewed cases"):
            self.build()

    def test_conversion_subset(self):
        counts = report.matrix_counts(
            {
                "counts": {"conversion_match": 1, "needs_conversion": 2},
                "rows": [{}, {}, {}],
            }
        )
        self.assertEqual(counts["conversion match"], "1 / 2")
        self.assertEqual(counts["needs conversion"], "2 / 3")

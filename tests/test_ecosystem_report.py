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

    def test_generated_matches_count_a_target_only_once(self):
        case = {"match": True, "cli": True, "reviewed": True}
        row = {
            "package": "p",
            "target": "p.f",
            "inputs": [3],
            "default": case,
            "selected": case,
            "manual": case,
        }

        def generate():
            return report.generated_outcomes(
                {"p": {"p.f": [3]}}, {"Trial": {"rows": [row]}}
            )

        self.assertIn("Either generated version</th><td>1 / 1", generate())
        row["selected"] = dict(case, reviewed=False)
        with self.assertRaisesRegex(ValueError, "source review"):
            generate()
        row["inputs"] = [4]
        with self.assertRaisesRegex(ValueError, "inputs differ"):
            generate()

    def save(self, name, value):
        path = self.folder / name
        path.write_text(json.dumps(value))
        return path

    def build(self, label="Historical", widgets=()):
        return report.generate(
            argparse.Namespace(
                manifest=ROOT / "targets.json",
                before=None,
                matrix=[(label, self.save("matrix", self.matrix))],
                transport=[],
                widgets=widgets,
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
        self.assertNotIn("widgets", page)
        self.assertNotIn(str(self.folder), page)

    def widget_pair(self):
        manifest = json.loads((ROOT / "targets.json").read_bytes())
        for host in ("native", "web"):
            folder = self.folder / ("external-" + host)
            folder.mkdir()
            self.save(
                folder / "build.json",
                {
                    "host": host,
                    "manifest": self.matrix["manifest_sha256"],
                    "hug": "binary",
                    "projections": "expectations",
                    "python": "Python 3",
                    "chromium": "123",
                },
            )
            for i, case in enumerate(self.matrix["rows"]):
                self.save(
                    folder / (case["target"] + ".json"),
                    {
                        "host": host,
                        "target": case["target"],
                        "package": case["package"],
                        "values": manifest[case["package"]][case["target"]],
                        "expected": "private fixture",
                        "status": ("result", "error", "driver_error")[min(i, 2)],
                        "warning": "private fixture" if i < 2 else "",
                        "confirmed": i < 2,
                        "cancel_preserved": i == 0,
                        "truncated": host == "web",
                        "result_match": False,
                        "semantic_match": host == "native",
                        "stderr": str(self.folder),
                    },
                )
        return [("Trial", self.folder)]

    def test_widget_outcomes_and_privacy(self):
        page = self.build(widgets=self.widget_pair())
        self.assertEqual(page.count('data-group="widgets"'), 108)
        self.assertIn('href="#widgets"', page)
        self.assertIn('value="widgets"', page)
        self.assertIn("result</th><td>1 / 54</td><td>1 / 54", page)
        self.assertIn(
            "incomplete previews among results</th><td>0 / 1</td><td>1 / 1", page
        )
        self.assertIn("trust prompt</th><td>2 / 54", page)
        self.assertIn("confirmed</th><td>2 / 54", page)
        self.assertIn("cancel preserved inputs</th><td>1 / 54", page)
        self.assertIn("semantic match</th><td>1 / 54</td><td>0 / 54", page)
        self.assertIn("exact match</th><td>0 / 54", page)
        self.assertIn("Trial · web · driver_error", page)
        self.assertNotIn("private fixture", page)
        self.assertNotIn(str(self.folder), page)

    def test_widget_pair_must_agree(self):
        runs = self.widget_pair()
        folder = self.folder / "external-web"
        path = folder / (self.matrix["rows"][0]["target"] + ".json")
        row = json.loads(path.read_bytes())
        for field, value in (
            ("host", "native"),
            ("values", None),
            ("expected", "changed"),
            ("semantic_match", "false"),
            ("status", "unknown"),
        ):
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, "widget|Widget"),
            ):
                self.save(path, {**row, field: value})
                self.build(widgets=runs)
        path.unlink()
        with self.assertRaisesRegex(ValueError, "Widget files differ"):
            self.build(widgets=runs)
        build = folder / "build.json"
        data = json.loads(build.read_bytes())
        self.save(build, {**data, "hug": "another build"})
        with self.assertRaisesRegex(ValueError, "Widget builds differ"):
            self.build(widgets=runs)
        self.save(build, {**data, "manifest": "different"})
        with self.assertRaisesRegex(ValueError, "Wrong host or manifest"):
            self.build(widgets=runs)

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

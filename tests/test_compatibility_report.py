"""Offline product report checks. No Hug installation or target imports required."""

import gzip
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "report", ROOT / "tools/compatibility_report.py"
)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


class CompatibilityReport(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.output = self.folder / "index.html"

    def write(self, name, data):
        path = self.folder / name
        path.write_text(json.dumps(data))
        return str(path)

    def build(self, *args):
        report.main([str(self.output), "--revision", "next", *args])
        return self.output.read_text()

    def denied(self, message, *args):
        error = io.StringIO()
        with redirect_stderr(error), self.assertRaises(SystemExit):
            self.build(*args)
        self.assertIn(message, error.getvalue())

    def matrix(self):
        data = json.loads(
            gzip.decompress((report.SUITE / "baseline.json.gz").read_bytes())
        )
        for i, row in enumerate(data["rows"]):
            row.update(
                semantic_match=i < 3,
                result_match=i < 2,
                output="omit-this-reply",
                error="omit-this-error",
            )
        data["counts"]["semantic_match"] = 999
        return data

    def test_recounts_results_and_labels_stale_sources_without_payloads(self):
        path = self.write("matrix.json", self.matrix())
        page = self.build("--matrix", "prior", path)
        self.assertIn("3/54", page)
        self.assertIn("2/54", page)
        self.assertIn("Stale / other build", page)
        self.assertIn("Trial · Missing", page)
        self.assertNotIn("999/54", page)
        self.assertNotIn("omit-this", page)
        self.assertNotIn(str(self.folder), page)
        self.assertIn(report.digest(Path(path).read_bytes()), page)
        self.assertEqual(page, self.build("--matrix", "prior", path))

    def test_rejects_changed_manifest_and_duplicate_or_missing_targets(self):
        data = self.matrix()
        data["rows"][1] = data["rows"][0]
        self.denied("repeated", "--matrix", "next", self.write("matrix", data))
        data["rows"].pop()
        self.denied("missing", "--matrix", "next", self.write("matrix", data))
        data["manifest_sha256"] = "changed"
        self.denied("manifest", "--matrix", "next", self.write("matrix", data))
        self.assertFalse(self.output.exists())

    def test_holdout_requires_original_lock_inputs_and_exact_expectations(self):
        raw = (report.SUITE / "holdout.json").read_bytes()
        rows = [
            {"package": p, "target": t, "inputs": v, "expected": e}
            for p, group in json.loads(raw)["cases"].items()
            for t, (v, e) in group.items()
        ]
        data = {
            "rows": rows,
            "manifest_sha256": report.digest(raw),
            "lock_sha256": report.digest(
                (report.SUITE / "requirements.txt").read_bytes()
            ),
        }
        report.validate_cases("holdout", data)
        rows[0]["inputs"] = []
        with self.assertRaisesRegex(ValueError, "inputs"):
            report.validate_cases("holdout", data)
        rows[0]["expected"] = "changed"
        with self.assertRaisesRegex(ValueError, "expectation"):
            report.validate_cases("holdout", data)
        data["lock_sha256"] = "changed"
        with self.assertRaisesRegex(ValueError, "dependency"):
            report.validate_cases("holdout", data)

    def test_selected_recipes_count_once_and_only_explicit_matches_count(self):
        row = {
            "default": {"match": True},
            "selected": {"match": True},
            "manual": {"match": True},
        }
        self.assertEqual(report.wrappers(row), [True, True, True, True])
        row["default"]["match"] = None
        self.assertEqual(report.wrappers(row), [False, True, True, True])
        row["selected"] = None
        self.assertEqual(report.wrappers(row), [False, None, False, True])

    def test_generated_method_does_not_change_original_score(self):
        row = {
            "target": "lib.Template",
            "package": "lib",
            "default": {"match": False},
            "selected": None,
            "method": {"match": True, "flags": ["--construct"]},
            "manual": {"match": True},
        }
        item = report.Receipt("next", Path("generated.json"), "sha", {"rows": [row]})
        result = report.adaptations((None, item))
        self.assertIn("yields 1/1", result)
        self.assertIn("0/1", result)
        self.assertFalse(report.wrappers(row)[2])

    def test_no_external_assets_and_escaped_evidence(self):
        path = self.write(
            "session.json",
            [
                {
                    "target": "x</script><script>alert(1)",
                    "method": "go",
                    "expected": "<tag>",
                    "matched": True,
                }
            ],
        )
        page = self.build("--session", "next", path, "--artifact", "other", path)
        self.assertIn("&lt;tag&gt;", page)
        self.assertNotIn("x</script>", page)
        self.assertNotIn(" src=", page)
        self.assertIn("default-src 'none'", page)
        self.assertIn("1/1 matched", page)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)

    def test_rendered_modules_are_deduplicated_and_session_is_separate(self):
        rows = [
            {"module": "a", "symbol": "x", "status": "passed"},
            {"module": "a", "symbol": "y", "status": "passed"},
            {"module": "b", "symbol": "z", "status": "read-only"},
        ]
        page = self.build(
            "--rendered", "old", self.write("hosts.json", {"native": {"rows": rows}})
        )
        self.assertIn("2/3", page)
        self.assertIn('data-label="Passing modules" class="">1</td>', page)
        self.assertIn("read-only", page)
        self.assertNotIn("2/3 matched", page)

    def test_combined_browser_journeys_do_not_duplicate_details(self):
        row = {"module": "extra", "symbol": "concat", "status": "passed"}
        data = {
            "web_supplement": {"rows": [row]},
            "combined_web": {"rows": [row, dict(row, module="other")]},
        }
        page = self.build("--rendered", "trial", self.write("hosts.json", data))
        self.assertIn("Chromium supplement", page)
        self.assertIn("Chromium combined", page)
        self.assertIn("2/2", page)
        self.assertEqual(page.count(">concat</td>"), 1)

    def test_rendered_retries_do_not_erase_interruptions(self):
        rows = [
            {"module": "x", "symbol": "a", "status": "blocked"},
            {"module": "y", "symbol": "b", "status": "unmeasured"},
        ]
        data = {
            "web_first": {"rows": rows},
            "web": {"rows": [dict(r, status="passed") for r in rows]},
            "run_note": "<focus>",
        }
        page = self.build("--rendered", "next", self.write("hosts.json", data))
        self.assertIn("0/2", page)
        self.assertIn("2/2", page)
        self.assertIn('data-label="Modules attempted" class="">1</td>', page)
        self.assertIn('data-label="Unmeasured journeys" class="">1</td>', page)
        self.assertIn("&lt;focus&gt;", page)

    def test_rendered_objects_retain_their_source_and_denominator(self):
        data = [
            {
                "host": "web",
                "journey": "date",
                "observation": "correct year",
                "status": "passed",
            },
            {
                "host": "native",
                "journey": "date",
                "observation": "unavailable",
                "status": "blocked",
            },
        ]
        page = self.build("--visual", "other renderer", self.write("visual.json", data))
        self.assertIn("1/2 rendered journeys passed", page)
        self.assertIn("Stale / other build · other renderer", page)
        self.assertNotIn("1/2 matched", page)

    def test_distinct_names_and_duplicate_raw_paths(self):
        rows = [["a.x", "a.x"], ["b.x", "a.x"]]
        page = self.build("--distinct", "next", self.write("names", rows))
        self.assertIn('data-label="Distinct static names" class="">1</td>', page)
        self.denied(
            "duplicate raw", "--distinct", "next", self.write("names", rows * 2)
        )

    def test_regression_requires_all_named_adapters_and_restored_revision(self):
        names = ["python", "cli", "tui", "flutter", "flutter_web", "http", "mcp"]
        data = {
            "plan": {
                "code": 0,
                "report": {
                    "executed": False,
                    "runtime_checked": False,
                    "revision": "a",
                    "cases": [{"adapters": names}],
                },
            }
        }
        for phase in ("before", "broken", "restored"):
            broken = phase == "broken"
            checks = [
                {"adapter": k, "status": "failed" if broken else "passed"}
                for k in names
            ]
            data[phase] = {
                "code": int(broken),
                "report": {"revision": "b" if broken else "a", "checks": checks},
            }
        path = self.write("objects.json", data)
        page = self.build("--seven", "next", path)
        self.assertEqual(page.count('data-label="As expected" class="yes"'), 3)
        data["restored"]["report"]["revision"] = "b"
        data["before"]["report"]["checks"].pop()
        page = self.build("--seven", "next", self.write("objects.json", data))
        self.assertEqual(page.count('data-label="As expected" class="no"'), 2)
        self.denied("same source", "--seven", "next", path, "--seven", "other", path)

    def test_never_overwrite_a_receipt(self):
        self.output.write_text("original")
        self.denied("overwrite", "--matrix", "next", str(self.output))
        self.assertEqual(self.output.read_text(), "original")
        self.denied("at least one evidence file")

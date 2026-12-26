"""Installed interface plans disclose check scope without starting any adapter."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class FixturePlan(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="hug plan "))
        )
        self.marker = self.root / "imported"
        self.source = self.root / "file.py"
        self.fixture = self.root / "file.quote.hug.json"
        self.source.write_text(
            f"from pathlib import Path\nPath({str(self.marker)!r}).touch()\n"
            "import missing_plan_dependency\n"
            "def quote(weight: float): return weight * 1.25\n",
            encoding="utf-8",
        )

    def invoke(self, target="quote", *, status=0, options=("--plan", "--json")):
        before = set(self.root.iterdir())
        result = subprocess.run(
            [HUG, "test", target, "--interfaces", *options],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable, HUG_BROWSER="unavailable"),
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=10,
        )
        self.assertFalse(self.marker.exists())
        self.assertEqual(before, set(self.root.iterdir()))
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("CANARY", result.stdout + result.stderr)
        self.assertNotIn(str(self.root), result.stdout + result.stderr)
        if status:
            self.assertEqual(result.stdout, "")
            self.assertNotIn("Traceback", result.stderr)
            self.assertTrue(result.stderr.strip())
            return None
        self.assertFalse(result.stderr)
        return json.loads(result.stdout)

    def test_quotes_match_the_selected_checks_and_do_not_print_values(self):
        shutil.copytree(EXAMPLES / "quotes", self.root, dirs_exist_ok=True)
        report = self.invoke("file.py:quote_shipping")
        self.assertEqual(
            report,
            {
                "version": 1,
                "executed": False,
                "runtime_checked": False,
                "requires_trust": True,
                "external_effects": "unknown",
                "reset": "fresh_process_and_directory_per_check",
                "doctest": False,
                "docs": False,
                "presentation": False,
                "cases": [
                    {
                        "index": i,
                        "source": "example",
                        "adapters": ["python", "cli", "http"],
                        "expectation": "returns",
                    }
                    for i in (1, 2, 3)
                ]
                + [
                    {
                        "index": 4,
                        "source": "explicit",
                        "adapters": ["http"],
                        "expectation": "error",
                    }
                ],
            },
        )

    def configure(self, case, **extra):
        self.fixture.write_text(json.dumps({"version": 1, "cases": [case], **extra}))

    def test_explicit_wires_keep_doctest_and_docs_without_browser_or_qt_startup(self):
        inputs = {"weight": "CANARY"}
        self.configure(
            {"native": inputs, "browser": inputs, "expect": "CANARY"},
            docs="CANARY docs",
        )
        report = self.invoke()
        self.assertEqual(report, self.invoke(options=("--plan",)))
        self.assertTrue(report["doctest"])
        self.assertTrue(report["docs"])
        self.assertFalse(report["presentation"])
        self.assertEqual(
            report["cases"],
            [
                {
                    "index": 1,
                    "source": "explicit",
                    "adapters": ["browser", "native"],
                    "expectation": "returns",
                }
            ],
        )
        (self.root / "file.hug.toml").write_text('[quote]\ntitle = "CANARY"\n')
        self.assertTrue(self.invoke()["presentation"])

    def test_plan_rechecks_source_and_companion_changes(self):
        self.configure({"example": "CANARY", "adapters": ["http", "python"]})
        self.invoke(status=2)
        companion = self.root / "file.quote.examples.json"
        case = {
            "id": "CANARY",
            "inputs": {"weight": 10},
            "expectation": {"kind": "returns", "value": 12.5},
        }
        companion.write_text(json.dumps({"version": 1, "cases": [case]}))
        self.assertEqual(self.invoke()["cases"][0]["adapters"], ["python", "http"])
        self.source.write_text(
            self.source.read_text(encoding="utf-8").replace("weight", "mass"),
            encoding="utf-8",
        )
        self.invoke(status=2)
        self.fixture.write_text('{"version":1, "cases":[], "cases":["CANARY"]}')
        self.invoke(status=2)

    def test_missing_or_conflicting_options_never_start_a_fixture(self):
        self.invoke(status=2)
        self.fixture.mkdir()
        self.invoke(status=2)
        self.fixture.rmdir()
        self.configure({"python": {"weight": 1}, "expect": 1.25})
        for options in (("--json",), ("--plan", "--plan"), ("--plan", "--show-result")):
            with self.subTest(options=options):
                self.invoke(status=2, options=options)

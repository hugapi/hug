"""Runtime checks report where a registration conflicts, without printing its value."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

PRELUDE = """import hug
from pathlib import Path
def first(): Path('called').touch()
def second(): Path('called').touch()
def address(): return "/private-marker"
"""


class RegistrationConflicts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / "app.py"

    def check(self, *options, status=1):
        run = subprocess.run(
            [HUG, "check", "--runtime", "app.py", "--strict", *options],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(run.returncode, status, run)
        self.assertNotIn("private-marker", run.stdout + run.stderr)
        self.assertFalse((self.root / "called").exists())
        if "--json" in options:
            self.assertEqual(run.stderr, "")
            return json.loads(run.stdout)["diagnostics"]
        self.assertEqual(run.stdout, "")
        return run.stderr

    def test_duplicate_registrations_have_both_locations_in_text_and_json(self):
        for first, second, kind in [
            ("get(address())", "get(address())", "GET"),
            ("page(address())", "post(address())", "POST"),
            ("stream(address())", "ui(address())", "GET"),
            ("cli(address()[1:])", "cli(address()[1:])", "CLI"),
            ('get(address()+"/{book}")', 'post(address()+"/{other}")', "overlap"),
        ]:
            with self.subTest(kind=kind):
                self.file.write_text(
                    PRELUDE + f"hug.{first}(first)\n\nhug.{second}(second)\n"
                )
                (issue,) = self.check("--json")
                human = self.check()
                self.assertEqual(
                    issue["code"], "HUG-CLI-001" if kind == "CLI" else "HUG-ROUTE-001"
                )
                self.assertEqual(issue["evidence"], "runtime")
                self.assertIn(kind if kind != "CLI" else "commands", issue["reason"])
                for key in ("code", "reason", "correction", "severity"):
                    self.assertIn(issue[key], human)
                for item, line in [(issue, 8), (issue["related"], 6)]:
                    self.assertEqual(Path(item["file"]).name, "app.py")
                    self.assertEqual(
                        (
                            item["line"],
                            item["column"],
                            item["end_line"],
                            item["end_column"],
                        ),
                        (line, 1, line, 1),
                    )
                    self.assertIn(f"app.py:{line}:1", human)

    def test_other_module_and_lookalike_errors_stay_private(self):
        (self.root / "other.py").write_text(
            PRELUDE + "hug.get(address())(first)\nhug.get(address())(second)\n"
        )
        for source in (
            "import other",
            "raise ValueError('Duplicate GET /private-marker at lines 1 and 2.')",
        ):
            with self.subTest(source=source):
                self.file.write_text(source)
                (issue,) = self.check("--json")
                self.assertEqual(issue["code"], "HUG-IMPORT-001")
                self.assertIsNone(issue["related"])
                self.assertEqual(issue["line"], 1)
                self.assertNotIn("Related declaration", self.check())

    def test_same_path_allows_separate_get_and_post(self):
        self.file.write_text(
            PRELUDE + "hug.get(address())(first)\nhug.post(address())(second)\n"
        )
        self.assertEqual(self.check("--json", status=0), [])

    def test_composed_conflicts_name_both_sources_without_computed_values(self):
        for name in ("first", "second"):
            (self.root / f"{name}.py").write_text(
                PRELUDE + "group = hug.Group()\ngroup.put(address())(first)\n"
            )
        self.file.write_text(
            "import hug, first, second\napp = hug.Group()\n"
            "app.include(first.group)\napp.include(second.group)\n"
        )
        (issue,) = self.check("--json")
        self.assertEqual(issue["code"], "HUG-ROUTE-001")
        self.assertIn("PUT", issue["reason"])
        self.assertEqual(Path(issue["file"]).name, "second.py")
        self.assertEqual(Path(issue["related"]["file"]).name, "first.py")

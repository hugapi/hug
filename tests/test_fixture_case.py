"""An installed interface replay spends effort only on the selected check."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG


class FixtureCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="hug case "))
        )
        self.log = self.root / "events"
        self.source = self.root / "file.py"
        self.fixture = self.root / "file.quote.hug.json"
        self.source.write_text(
            f'''from pathlib import Path

def _record(event):
    with Path({str(self.log)!r}).open("a") as log:
        print(event, file=log)

_record("import")

def quote(weight: int):
    """Calculate a quote.

    >>> quote(999)
    'deliberate doctest mismatch'
    """
    _record(weight)
    return "CANARY-" + str(weight)
''',
            encoding="utf-8",
        )
        self.fixture.write_text(
            json.dumps(
                {
                    "version": 1,
                    "docs": "CANARY deliberate documentation mismatch",
                    "cases": [
                        {
                            "python": {"weight": 1},
                            "cli": ["2"],
                            "http": {"weight": 3},
                            "expect": "CANARY-1",
                        },
                        {
                            "python": {"weight": 4},
                            "cli": ["5"],
                            "http": {"weight": 5},
                            "expect": "CANARY-5",
                        },
                        {
                            "http": {"weight": "CANARY-invalid"},
                            "error": {"field": "weight", "code": "invalid_integer"},
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )

    def invoke(self, *options, status=0):
        proc = subprocess.run(
            [HUG, "test", "quote", "--interfaces", *options],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            check=False,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(proc.returncode, status, proc)
        self.assertNotIn("CANARY", proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        if status == 2:
            self.assertEqual(proc.stdout, "")
            self.assertTrue(proc.stderr.strip())
            self.assertFalse(self.log.exists())
            return proc.stderr
        self.assertEqual(proc.stderr, "")
        return json.loads(proc.stdout)

    def review(self):
        plan = self.invoke("--plan", "--json")
        self.assertTrue(plan["doctest"])
        self.assertTrue(plan["docs"])
        self.assertFalse(self.log.exists())
        return plan["revision"]

    def test_review_binds_only_effective_extension_selection(self):
        project = self.root / "pyproject.toml"
        project.write_text(
            '[tool.hug.extensions]\nenabled=["One", "Other_Wheel"]\ndisabled=["one"]'
        )
        revision = self.review()
        project.write_text(
            'private="CANARY"\n[tool.hug.extensions]\ndisabled=["ONE"]\nenabled=["other-wheel"]'
        )
        self.assertEqual(self.review(), revision)
        project.write_text('[tool.hug.extensions]\ndisabled=["Other.Wheel"]')
        self.assertIn(
            "Review a fresh plan",
            self.invoke(*self.selection(1, "python", revision), status=2),
        )
        project.write_text('[tool.hug.extensions]\ndisabled="CANARY"')
        self.assertIn("pyproject.toml", self.invoke("--plan", "--json", status=2))
        self.assertIn(
            "pyproject.toml",
            self.invoke(*self.selection(1, "python", revision), status=2),
        )

    @staticmethod
    def selection(index, adapter, revision):
        return (
            "--case",
            str(index),
            "--adapter",
            adapter,
            "--review",
            revision,
            "--json",
        )

    def test_one_adapter_only_even_with_other_failing_checks(self):
        revision = self.review()
        for index, adapter, weight, passed in (
            (1, "python", 1, True),
            (1, "cli", 2, False),
            (1, "http", 3, False),
            (2, "python", 4, False),
            (2, "cli", 5, True),
            (2, "http", 5, True),
            (3, "http", None, True),
        ):
            with self.subTest(index=index, adapter=adapter):
                self.log.unlink(missing_ok=True)
                receipt = self.invoke(
                    *self.selection(index, adapter, revision), status=0 if passed else 1
                )
                self.assertEqual(
                    receipt,
                    {"version": 1, "case": index, "adapter": adapter, "passed": passed},
                )
                self.assertIs(receipt["passed"], passed)
                events = ["import"] if weight is None else ["import", str(weight)]
                self.assertEqual(self.log.read_text().splitlines(), events)

    def test_reject_source_or_fixture_drift_before_import(self):
        revision = self.review()
        for path in (self.source, self.fixture):
            with self.subTest(file=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                error = self.invoke(*self.selection(1, "python", revision), status=2)
                self.assertIn("fresh plan", error)
                path.write_bytes(original)

    def test_reject_unsatisfied_script_before_import(self):
        self.source.write_bytes(
            b'# /// script\n# requires-python = ">=99"\n# dependencies = []\n# ///\n'
            + self.source.read_bytes()
        )
        revision = self.review()
        for adapter in ("python", "cli", "http"):
            with self.subTest(adapter=adapter):
                error = self.invoke(*self.selection(1, adapter, revision), status=2)
                self.assertIn("script requirements", error)

    def test_reject_invalid_selection_before_import(self):
        revision = self.review()
        good = self.selection(1, "cli", revision)
        for invalid in (
            *(
                self.selection(index, "cli", revision)
                for index in ("0", "01", "+1", "-1", "4", "one")
            ),
            *(
                self.selection(3, adapter, revision)
                for adapter in (
                    "python",
                    "cli",
                    "native",
                    "browser",
                    "docs",
                    "test",
                    "CANARY",
                )
            ),
            self.selection(1, "cli", "CANARY"),
            good[:-1],
            good[:4] + ("--json",),
            good + ("--json",),
        ):
            with self.subTest(options=invalid):
                self.invoke(*invalid, status=2)

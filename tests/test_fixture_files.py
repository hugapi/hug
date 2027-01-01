"""Standalone UI fixtures cannot supply a file, even in a later case."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._fixture_files import FileFixtureError, check_files

from hug import _fixtures
from test_runtime import HUG

FILE = "Annotated[bytes, hug.File(max_bytes=24_000)]"
DIRECT = {"python": {"data": "abc"}, "expect": 3}


class FixtureFiles(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.marker = self.root / "imported"
        self.source = self.root / "file.py"
        self.fixture = self.root / "file.measure.hug.json"

    def configure(self, annotation, *cases):
        self.source.write_text(
            f'''from pathlib import Path
from typing import Annotated
import hug

Path({str(self.marker)!r}).touch()
CANARY_LIMIT = 24_000

def measure(data: {annotation}):
    """Measure the input length.

    >>> measure(b'abc')
    3
    """
    return len(data)
''',
            encoding="utf-8",
        )
        self.fixture.write_text(json.dumps({"version": 1, "cases": cases}))

    def invoke(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable, HUG_BROWSER="unavailable"),
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=20,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("CANARY", result.stdout + result.stderr)
        self.assertNotIn(str(self.root), result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if status:
            self.assertEqual(result.stdout, "")
            self.assertFalse(self.marker.exists())
        return result

    def interfaces(self, *args, status=0):
        return self.invoke("test", "measure", "--interfaces", *args, status=status)

    def test_file_cases_block_the_whole_plan_before_any_trusted_import(self):
        for adapter, value in (("browser", {"data": "CANARY.png"}), ("native", {})):
            with self.subTest(adapter=adapter):
                ui = {adapter: value, "expect": 3}
                self.configure("str", DIRECT, ui)
                plan = json.loads(self.interfaces("--plan", "--json").stdout)
                self.assertEqual(plan["version"], 1)
                self.assertFalse(self.marker.exists())
                self.configure(FILE, DIRECT, ui)
                for flags in (
                    (),
                    ("--plan", "--json"),
                    (
                        "--case",
                        "1",
                        "--adapter",
                        "python",
                        "--review",
                        plan["revision"],
                        "--json",
                    ),
                ):
                    result = self.interfaces(*flags, status=2)
                    self.assertIn(f"case 2 {adapter}", result.stderr)
                    self.assertIn("hug.File", result.stderr)
                    self.assertIn("No examples ran.", result.stderr)

    def test_computed_limit_still_blocks_without_disclosing_the_expression(self):
        ui = {"native": {"data": "CANARY"}, "expect": 1}
        self.configure(FILE.replace("24_000", "CANARY_LIMIT"), ui)
        report = json.loads(self.invoke("inspect", "measure", "--json").stdout)
        self.assertIsNone(report["fields"][0]["control"])
        self.assertIs(report["unresolved_file_hint"], True)
        self.assertIn("hug.File", self.interfaces("--plan", status=2).stderr)

    def test_direct_python_only_preserves_ordinary_argument_semantics(self):
        self.configure(FILE, DIRECT)
        report = json.loads(self.invoke("inspect", "measure", "--json").stdout)
        self.assertNotIn("unresolved_file_hint", report)
        self.assertEqual(report["fields"][0]["control"], "file")
        self.assertIn("case 1 python: PASS", self.interfaces().stdout)
        self.assertTrue(self.marker.exists())

    def test_preflight_uses_the_frozen_source_and_refuses_failed_inspection(self):
        self.configure(FILE, {"browser": {}, "expect": 1})
        fixture = _fixtures._read(self.fixture.read_bytes())
        source = self.source.read_bytes()
        self.source.write_text("def measure(data: str): return len(data)\n")
        with self.assertRaisesRegex(FileFixtureError, "hug.File"):
            check_files(HUG, self.source, "measure", fixture, source=source)
        with patch.object(_fixtures, "_process", side_effect=OSError("CANARY")):
            with self.assertRaises(FileFixtureError) as error:
                check_files(HUG, self.source, "measure", fixture)
            self.assertNotIn("CANARY", str(error.exception))
        self.assertFalse(self.marker.exists())

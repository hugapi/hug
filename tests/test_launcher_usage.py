"""Usage for an undecorated function invoked through the installed launcher."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG


class LauncherUsage(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "example.py").write_text(
            """
from pathlib import Path

def main(name: str, password: str = "private-default"):
    Path("called").touch()
    return name

def pair(first: str, second: int, *, full_name: str):
    Path("called").touch()
    return first
""",
            encoding="utf-8",
        )

    def launch(self, name, *args, status=2):
        result = subprocess.run(
            [HUG, "run", f"example.py:{name}", *args],
            cwd=self.root,
            check=False,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertEqual((self.root / "called").exists(), status == 0)
        return result

    def test_missing_argument(self):
        result = self.launch("main")
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            result.stderr.splitlines(),
            [
                "Usage: hug run [FILE.py]:main [OPTIONS] {name}",
                "Try 'hug run [FILE.py]:main --help' for help.",
                "main: name / required · name is required.",
            ],
        )

    def test_partial_input(self):
        result = self.launch("pair", "private-value")
        self.assertEqual(
            result.stderr.splitlines()[0],
            "Usage: hug run [FILE.py]:pair [OPTIONS] {first} {second}",
        )
        self.assertIn("full_name / required", result.stderr)
        self.assertNotIn("private-value", result.stderr)

    def test_invalid_value(self):
        result = self.launch("pair", "one", "two", "--full-name", "Ada")
        self.assertIn("Invalid value", result.stderr)
        self.assertNotIn("Usage:", result.stderr)

    def test_valid_input(self):
        result = self.launch("main", "Ada", status=0)
        self.assertEqual(result.stdout, "Ada\n")
        self.assertEqual(result.stderr, "")

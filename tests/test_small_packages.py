"""An application for one small package behaves the same with hug-dev installed."""

import subprocess
import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1] / "packages" / "tests"


class SmallPackages(unittest.TestCase):
    def check(self, name):
        found = subprocess.run(
            [sys.executable, "-I", TESTS / name],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        self.assertEqual(found.returncode, 0, found.stderr[-3000:])

    def test_core(self):
        self.check("test_core.py")

    def test_action(self):
        self.check("test_action.py")

    def test_progress(self):
        self.check("test_progress.py")

    def test_records(self):
        self.check("test_records.py")

    def test_declarations(self):
        self.check("test_declarations.py")

    def test_content(self):
        self.check("test_content.py")

    def test_cli(self):
        self.check("test_cli.py")

    def test_http(self):
        self.check("test_http.py")

    def test_mcp(self):
        self.check("test_mcp.py")

    def test_storage(self):
        self.check("test_storage.py")

    def test_tui(self):
        self.check("test_tui.py")


if __name__ == "__main__":
    unittest.main()

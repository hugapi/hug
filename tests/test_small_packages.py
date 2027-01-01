"""An application for hug-cli alone behaves the same once hug-dev is installed."""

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

    def test_cli(self):
        self.check("test_cli.py")


if __name__ == "__main__":
    unittest.main()

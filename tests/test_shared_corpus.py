"""Every interface gives one function the same meaning. See tests/corpus."""

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

RUN = Path(__file__).resolve().parent / "corpus/run.py"


class SharedCorpus(unittest.TestCase):
    def corpus(self, *args):
        result = subprocess.run(
            [sys.executable, "-I", RUN, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
            check=False,
        )
        self.assertEqual(
            result.returncode, 0, result.stdout[-6000:] + result.stderr[-2000:]
        )
        return result.stdout

    def test_every_installed_interface(self):
        output = self.corpus("--rounds", "60")
        for name in ("command", "cli", "http", "local", "static spelling"):
            self.assertIn(f"{name}: ", output)
        self.assertEqual("\nmcp: " in output, bool(importlib.util.find_spec("mcp")))

    def test_an_unlisted_difference_fails(self):
        # The check itself has to notice a parser that drifts.
        script = f"""
import runpy, sys
sys.argv = ["run", "command"]
import hug._command
hug._command.parse_integer = int
runpy.run_path({str(RUN)!r}, run_name="__main__")
"""
        result = subprocess.run(
            [sys.executable, "-I", "-c", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("--count=1_000", result.stdout)


if __name__ == "__main__":
    unittest.main()

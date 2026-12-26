"""Stale examples cannot hide live usage or trigger a sample invocation."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG


class ExampleRecovery(unittest.TestCase):
    def test_bad_companion_preserves_help_and_single_function_docs(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "rates.py").write_text(
            'def quote(mass: float):\n    raise AssertionError("called")\n'
        )
        path = root / "rates.quote.examples.json"
        for invalid in (
            '{"version":1,"cases":[{"id":"old","inputs":{"weight":10},"expectation":{"kind":"returns","value":"private-canary"}}]}',
            "private-canary" * 5000,
        ):
            path.write_text(invalid)
            for args in (("run", "quote", "--help"), ("docs", "quote")):
                with self.subTest(command=args):
                    result = subprocess.run(
                        [HUG, *args],
                        cwd=root,
                        env=dict(os.environ, HUG_PYTHON=sys.executable),
                        text=True,
                        capture_output=True,
                        timeout=10,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("mass", result.stdout)
                    self.assertIn("hug inspect quote --examples", result.stderr)
                    self.assertNotIn("private-canary", result.stdout + result.stderr)

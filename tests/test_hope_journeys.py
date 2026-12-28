"""Exercise the reviewed session benchmark with disposable output."""

import json
import subprocess
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

TRIAL = Path(__file__).resolve().parents[1] / "benchmarks/ecosystem/session_journeys.py"


@unittest.skipUnless(
    find_spec("hug") and TRIAL.is_file(), "requires installed Hug and benchmark"
)
class SessionJourneys(unittest.TestCase):
    def test_private_chains_and_fresh_replays(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        report = root / "chains.json"

        def run(*args):
            return subprocess.run(
                [sys.executable, "-IB", str(TRIAL), str(report), *args],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )

        denied = run()
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("--replay", denied.stderr)
        self.assertFalse(report.exists())
        completed = run("--replay")
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        saved = report.read_bytes()
        rows = json.loads(saved)
        self.assertGreaterEqual(len({row["target"] for row in rows}), 27)
        for row in rows:
            with self.subTest(target=row["target"]):
                self.assertTrue(row["passed"], row)
                self.assertEqual(len(row["steps"]), 3)
        self.assertNotEqual(run("--replay").returncode, 0)
        self.assertEqual(report.read_bytes(), saved)

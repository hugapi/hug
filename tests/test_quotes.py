"""Keep the public shipping walkthrough and its independent expectations runnable."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG


class ShippingExamples(unittest.TestCase):
    def test_walkthrough_and_price_regression(self):
        parent = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = shutil.copytree(
            Path(__file__).resolve().parents[1] / "examples/quotes", parent / "quotes"
        )

        def run(*args, expected=0):
            result = subprocess.run(
                [HUG, *args],
                cwd=root,
                capture_output=True,
                text=True,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                check=False,
                timeout=30,
            )
            output = result.stdout + result.stderr
            self.assertEqual(result.returncode, expected, output)
            return output

        target = "quote_shipping"
        for output in (
            run("inspect", target, "--examples"),
            run("docs", target),
            run("run", target, "--help"),
        ):
            for text in (
                "International",
                "Domestic",
                "12.5",
                "45",
                "Empty",
                "Negative",
                "ValueError",
            ):
                self.assertIn(text, output)
        self.assertIn("4 examples, 0 failed", run("test", target))
        self.assertIn("PASS", run("test", target, "--example", "Negative"))
        self.assertEqual(run("test", target, "--interfaces").count(": PASS"), 10)
        script = root / "file.py"
        script.write_text(script.read_text().replace("4.50", "5.00"))
        self.assertIn("1 failed", run("test", target, expected=1))
        failures = run("test", target, "--interfaces", expected=1)
        for adapter in ("python", "cli", "http"):
            self.assertIn(f"case 2 {adapter}: FAIL", failures)
        self.assertEqual(failures.count(": FAIL"), 3)

"""Install Hug with the browser extra and run playwright install chromium."""

import json
import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

from hug._browser_fixture import run

SHIPPING = Path(__file__).resolve().parents[1] / "examples" / "shipping" / "file.py"
HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")


class BrowserFixtures(unittest.TestCase):
    def interfaces(self, source, cases):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "file.py").write_text(source, encoding="utf-8")
            Path(root, "file.calculate_shipping.hug.json").write_text(
                json.dumps({"version": 1, "cases": cases}), encoding="utf-8"
            )
            before = set(Path(root).iterdir())
            result = subprocess.run(
                [HUG, "test", "calculate_shipping", "--interfaces"],
                cwd=root,
                check=False,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(set(Path(root).iterdir()), before)
            return result

    def test_shipping_in_disposable_processes(self):
        result = self.interfaces(
            SHIPPING.read_text(encoding="utf-8"),
            [
                {"browser": {"weight": "10"}, "expect": 12.5},
                {"browser": {"weight": "10", "international": True}, "expect": 45},
                {
                    "browser": {"weight": "bad"},
                    "error": {"field": "weight", "code": "invalid_float"},
                },
            ],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for index in range(1, 4):
            self.assertIn(f"case {index} browser: PASS", result.stdout)

    def test_mismatch_reports_only_case(self):
        result = self.interfaces(
            'def calculate_shipping(note: str): return "private-result-" + note',
            [{"browser": {"note": "private-input"}, "expect": "private-expected"}],
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("case 1 browser: FAIL", result.stderr)
        self.assertNotIn("private-", result.stderr + result.stdout)

    def test_async_handler_only_runs_once_for_valid_submission(self):
        calls = []

        async def quote(weight: float, international: bool = True):
            calls.append((weight, international))
            return "<Local & regional>"

        self.assertTrue(
            run(
                quote,
                {
                    "browser": {"weight": "1", "international": False},
                    "expect": "<Local & regional>",
                },
            )
        )
        self.assertTrue(
            run(
                quote,
                {
                    "browser": {"weight": "bad"},
                    "error": {"field": "weight", "code": "invalid_float"},
                },
            )
        )
        self.assertEqual(calls, [(1.0, False)])

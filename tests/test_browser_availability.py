"""The installed CLI must validate optional browser support before running examples."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG


class BrowserAvailability(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cache = self.root / "private-empty-browser-cache"
        self.cache.mkdir()
        self.marker = self.root / "imported"
        (self.root / "file.py").write_text(
            f'''from pathlib import Path
Path({str(self.marker)!r}).touch()

def quote(weight: float):
    """
    >>> quote(10)
    12.5
    """
    return weight * 1.25
''',
            encoding="utf-8",
        )

    def exercise(self, *cases):
        (self.root / "file.quote.hug.json").write_text(
            json.dumps({"version": 1, "cases": cases}), encoding="utf-8"
        )
        return subprocess.run(
            [HUG, "test", "quote", "--interfaces"],
            cwd=self.root,
            env=dict(
                os.environ,
                HUG_PYTHON=sys.executable,
                HUG_BROWSER="firefox",
                PLAYWRIGHT_BROWSERS_PATH=str(self.cache),
            ),
            capture_output=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )

    def test_missing_browser_stops_before_doctest_and_other_adapters(self):
        # Exercise the missing-package diagnostic in a core installation
        # and a missing executable in an environment with Playwright installed.
        browser = {"browser": {"weight": "10"}, "expect": 12.5}
        direct = {"python": {"weight": 10}, "expect": 12.5}
        for cases in ((browser,), (direct, browser)):
            with self.subTest(cases=cases):
                result = self.exercise(*cases)
                self.assertFalse(self.marker.exists())
                self.assertEqual(result.returncode, 2)
                self.assertIn("playwright install firefox", result.stderr)
                self.assertNotIn(": PASS", result.stdout)
                self.assertNotIn(self.cache.name, result.stdout + result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_unused_browser_does_not_block_a_python_case(self):
        result = self.exercise({"python": {"weight": 10}, "expect": 12.5})
        self.assertEqual(result.returncode, 0, result)
        self.assertIn("doctest: PASS", result.stdout)
        self.assertIn("case 1 python: PASS", result.stdout)
        self.assertIn("case 1 browser: SKIP", result.stdout)
        self.assertTrue(self.marker.exists())

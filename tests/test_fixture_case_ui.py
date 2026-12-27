"""One reviewed UI check must never run adjacent adapters or doctests."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

HAS_FLUTTER = importlib.util.find_spec("hug_flutter") is not None


class SelectedForm(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="hug form "))
        )
        self.events = self.root / "events"
        (self.root / "file.py").write_text(
            f'''from pathlib import Path
events = Path({str(self.events)!r})
with events.open("a") as log:
    print("import", file=log)

def quote(weight: float):
    """
    >>> quote(100)
    125.0
    """
    print("CANARY")
    with events.open("a") as log:
        print(weight, file=log)
    return weight * 1.25
''',
            encoding="utf-8",
        )
        controls = {"weight": "10"}
        fixture = {
            "version": 1,
            "docs": "CANARY unselected",
            "cases": [
                {"python": {"weight": 3}, "expect": 0},
                {
                    "python": {"weight": 10},
                    "browser": controls,
                    "native": controls,
                    "expect": 12.5,
                },
            ],
        }
        (self.root / "file.quote.hug.json").write_text(json.dumps(fixture))
        self.settings = self.root / "file.hug.toml"
        self.settings.write_text('[quote.fields.weight]\nlabel = "CANARY weight"\n')
        self.revision = self.invoke("--plan")["revision"]
        self.assertFalse(self.events.exists())

    def invoke(self, *args, status=0, browser="unavailable"):
        result = subprocess.run(
            [HUG, "test", "quote", "--interfaces", *args, "--json"],
            cwd=self.root,
            capture_output=True,
            encoding="utf-8",
            env=dict(os.environ, HUG_PYTHON=sys.executable, HUG_BROWSER=browser),
            timeout=85 if browser != "unavailable" else 30,
            check=False,
        )
        self.assertNotIn("CANARY", result.stdout + result.stderr)
        self.assertEqual(result.returncode, status, result)
        if status == 2:
            self.assertFalse(self.events.exists())
            self.assertEqual(result.stdout, "")
            return result.stderr
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def select(self, adapter, **kwargs):
        return self.invoke(
            "--case", "2", "--adapter", adapter, "--review", self.revision, **kwargs
        )

    def check_single_submission(self, adapter, **kwargs):
        self.assertEqual(
            self.select(adapter, **kwargs),
            {"version": 1, "case": 2, "adapter": adapter, "passed": True},
        )
        self.assertEqual(
            self.events.read_text().splitlines(),
            ["import", "10" if adapter == "python" else "10.0"],
        )

    def test_presentation_change_refuses_both_renderers_before_checking_runtime(self):
        self.settings.write_text('[quote.fields.weight]\nlabel = "New weight"\n')
        for adapter in ("native", "browser"):
            with self.subTest(adapter=adapter):
                self.assertIn("fresh plan", self.select(adapter, status=2))

    def test_unavailable_ui_is_checked_only_when_selected(self):
        self.assertIn("hug[browser]", self.select("browser", status=2))
        if not HAS_FLUTTER:
            self.assertIn("hug[app]", self.select("native", status=2))
        self.check_single_submission("python")

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_native_does_not_require_a_working_browser(self):
        self.check_single_submission("native")

    @unittest.skipUnless(
        os.environ.get("HUG_BROWSER") and importlib.util.find_spec("playwright"),
        "select an installed Playwright engine with HUG_BROWSER",
    )
    def test_browser_only(self):
        self.check_single_submission("browser", browser=os.environ["HUG_BROWSER"])

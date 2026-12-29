"""A script cannot run module code until its requirements are satisfied."""

import importlib.util
import json
import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

from flutter_client import HAS_FLUTTER, client

HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")


class ScriptCli(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.file = self.root / "quote.py"

    def write(self, python=">=3.11", package="hug>=3.0.0a1"):
        self.file.write_text(
            f'# /// script\n# requires-python = "{python}"\n'
            f'# dependencies = ["{package}"]\n# ///\n'
            "from pathlib import Path\nPath('imported').touch()\n"
            "def quote(): return 42\n"
        )

    def cli(self, *args, status=0, env=None):
        p = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            env=env or dict(os.environ, HUG_PYTHON=sys.executable),
        )
        self.assertEqual(p.returncode, status, p)
        return p

    def test_offline_inspection(self):
        self.write(">=100", "pillow")
        before = self.file.read_bytes()
        report = json.loads(self.cli("inspect", "quote", "--json").stdout)
        self.assertEqual(report["script"]["dependencies"], ["pillow"])
        self.assertIn("Python >=100", self.cli("inspect", "quote").stdout)
        self.assertIn("pillow", self.cli("docs", "quote").stdout)
        self.cli("check", "quote.py")
        for action in ("test", "run", "serve", "ui"):
            if action == "ui" and HAS_FLUTTER:
                with client("raise AssertionError('unexpected launch')") as env:
                    result = self.cli(action, "quote", status=2, env=env)
            else:
                result = self.cli(action, "quote", status=2)
            if action == "ui" and not HAS_FLUTTER:
                self.assertIn("Flutter client missing", result.stderr)
                continue
            self.assertIn("quote.py:1", result.stderr)
            self.assertIn(
                env["HUG_PYTHON"] if action == "ui" else sys.executable, result.stderr
            )
        self.assertEqual(list(self.root.iterdir()), [self.file])
        self.assertEqual(self.file.read_bytes(), before)

    @unittest.skipUnless(importlib.util.find_spec("packaging"), "requires hug[scripts]")
    def test_environment_before_import(self):
        self.write(package="hug-test-missing-package-13579")
        p = self.cli("run", "quote", status=2)
        self.assertIn("which is not installed", p.stderr)
        self.assertFalse((self.root / "imported").exists())
        self.write()
        p = self.cli("run", "quote")
        self.assertEqual(p.stdout, "42\n")
        self.assertIn(sys.executable, p.stderr)
        self.assertTrue((self.root / "imported").exists())

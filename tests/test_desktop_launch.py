"""Launch boundaries must hold with or without optional desktop dependencies."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

QT = importlib.util.find_spec("PySide6") is not None


class DesktopLaunch(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "app.py"
        self.source.write_text(
            'open("called", "w").close()\ndef quote(x: int): return x\n'
        )

    def refuse(self, *args):
        response = subprocess.run(
            [HUG, "ui", "--native", *args],
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen"
            ),
            cwd=self.root,
            timeout=10,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(response.returncode, 2, response)
        self.assertFalse((self.root / "called").exists())
        self.assertNotIn("Traceback", response.stderr)
        self.assertNotIn("http://", response.stdout)
        return response.stderr

    def test_conflicts_precede_import(self):
        for option in ("--web", "--preview", "--native", "--no-open"):
            with self.subTest(option=option):
                self.refuse("quote", option)

    @unittest.skipIf(QT, "requires base install")
    def test_missing_extra_precedes_import(self):
        self.assertIn("hug[native]", self.refuse("quote"))

    @unittest.skipUnless(QT, "requires hug[native]")
    def test_no_implicit_identity_or_public_fallback(self):
        self.source.write_text("""import hug

def identify(request):
    open('called','w').close()

@hug.page('/', provide={'_actor': identify})
def home(*, _actor):
    open('called','w').close()
""")
        self.assertIn("public", self.refuse("app.py"))
        self.source.write_text("""import hug

def update(name: str, *, _actor):
    open('called','w').close()

@hug.page('/')
def home():
    return hug.form(update)
""")
        self.assertIn("Access required", self.refuse("app.py"))

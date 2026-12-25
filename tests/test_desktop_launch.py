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
            [HUG, "ui", *args],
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
                self.refuse("--native", "quote", option)
        for web in ("--web", "--preview", "--no-open"):
            for desktop in (("--sign-in",), ("--page", "/review")):
                with self.subTest(web=web, desktop=desktop):
                    self.refuse(*desktop, "app.py", web)

    @unittest.skipIf(QT, "requires base install")
    def test_missing_extra_precedes_import(self):
        for target in ("quote", "app.py:quote", "app.py"):
            with self.subTest(target=target):
                explanation = self.refuse(target)
                self.assertIn("hug[native]", explanation)
                self.assertIn("hug ui --web FILE.py:FUNCTION", explanation)
        self.source.write_text(
            'import hug\nopen("called", "w").close()\n'
            '@hug.page("/")\ndef home(): return hug.text("Hello")\n'
        )
        explanation = self.refuse("app.py")
        self.assertIn("hug[native]", explanation)
        self.assertIn("hug ui --web FILE.py", explanation)
        self.assertNotIn("FILE.py:FUNCTION", explanation)

    @unittest.skipUnless(QT, "requires hug[native]")
    def test_no_implicit_identity_or_public_fallback(self):
        self.source.write_text("""import hug

def identify(request):
    open('called','w').close()

@hug.page('/', provide={'_actor': identify})
def home(*, _actor):
    open('called','w').close()
""")
        self.assertIn("public", self.refuse("--native", "app.py"))
        source = self.source.read_text() + "\ndef quote(x: int): return x\n"
        for exports in ("", "__all__ = []", "__all__ = ['quote']"):
            with self.subTest(exports=exports):
                self.source.write_text(source + exports)
                self.assertIn("--sign-in", self.refuse("app.py"))
        self.source.write_text("""import hug

def update(name: str, *, _actor):
    open('called','w').close()

@hug.page('/')
def home():
    return hug.form(update)
""")
        self.assertIn("Access required", self.refuse("app.py"))

    @unittest.skipUnless(QT, "requires hug[native]")
    def test_fixed_nonroot_page_explains_selection(self):
        self.source.write_text(
            'import hug\n@hug.page("/review")\ndef review(): open("called", "w").close()\n'
        )
        self.assertIn("hug ui --page /PATH FILE.py", self.refuse("app.py"))

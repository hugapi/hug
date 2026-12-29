"""Launch boundaries with and without the optional Flutter package."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from flutter_client import HAS_FLUTTER, client, native
from test_runtime import HUG, server_process


class DesktopLaunch(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "app.py"
        self.source.write_text(
            'open("called", "w").close()\ndef quote(x: int): return x\n'
        )

    def refuse(self, *args, env=None):
        if env is None:
            env = dict(os.environ, HUG_PYTHON=sys.executable)
            for key in ("DISPLAY", "WAYLAND_DISPLAY"):
                env.pop(key, None)
        output = self.root / "stdout"
        errors = self.root / "stderr"
        with server_process(
            [HUG, "ui", *args], cwd=self.root, env=env, output=output, errors=errors
        ) as child:
            code = child.wait(timeout=10)
        stderr = errors.read_text(encoding="utf-8")
        self.assertEqual(code, 2, stderr)
        self.assertFalse((self.root / "called").exists())
        self.assertNotIn("Traceback", stderr)
        self.assertNotIn("http://", output.read_text(encoding="utf-8") + stderr)
        return stderr

    def test_conflicts_precede_import(self):
        for option in ("--web", "--preview", "--native", "--no-open"):
            with self.subTest(option=option):
                self.refuse("--native", "quote", option)
        for web in ("--web", "--preview", "--no-open"):
            for desktop in (("--sign-in",), ("--page", "/review")):
                with self.subTest(web=web, desktop=desktop):
                    self.refuse(*desktop, "app.py", web)

    @unittest.skipIf(HAS_FLUTTER, "requires base install")
    def test_missing_extra_precedes_import(self):
        for target in ("quote", "app.py:quote", "app.py"):
            with self.subTest(target=target):
                explanation = self.refuse(target)
                self.assertIn("hug[app]", explanation)
                self.assertIn("hug web --html", explanation)
        self.assertIn("hug web --html quote", self.refuse("quote"))
        catalog = self.refuse("stdlib")
        self.assertIn("hug tui stdlib", catalog)
        self.assertNotIn("--html", catalog)
        self.assertIn('--only-binary=:all: "hug[app]==3.0.0a2"', catalog)
        self.assertNotIn(
            "private-canary", self.refuse("--page", "/private-canary", "app.py")
        )
        self.source.write_text(
            'import hug\nopen("called", "w").close()\n'
            '@hug.page("/")\ndef home(): return hug.text("Hello")\n'
        )
        self.assertIn("hug[app]", self.refuse("app.py"))

    @native
    def test_mismatched_or_missing_runner_precedes_import(self):
        with client("raise AssertionError", protocol="stale") as env:
            self.assertIn("Incompatible Flutter", self.refuse("quote", env=env))
        with client("raise AssertionError", executable=False) as env:
            self.assertIn("Missing native client", self.refuse("quote", env=env))

    @native
    def test_default_and_explicit_desktop_open_without_calling_or_loading_qt(self):
        self.source.write_text("""import sys
assert 'PySide6' not in sys.modules

def quote(x: int):
    open("called", "w").close()
    return x
""")
        marker = self.root / "opened"
        with client(f"""
form = send('open')['root']
assert form['id'] == 'quote'
assert [field['name'] for field in form['fields']] == ['x']
Path({str(marker)!r}).touch()
print("private-client-message", file=sys.stderr)
""") as env:
            for args in (["quote"], ["--native", "app.py:quote"], ["app.py"]):
                with self.subTest(args=args):
                    result = subprocess.run(
                        [HUG, "ui", *args],
                        cwd=self.root,
                        env=env,
                        timeout=10,
                        capture_output=True,
                        check=False,
                        text=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue(marker.exists())
                    marker.unlink()
                    self.assertNotIn("private-client-message", result.stderr)
                    self.assertFalse((self.root / "called").exists())
                    self.assertNotIn("http://", result.stdout + result.stderr)

    @native
    def test_missing_display_precedes_import_without_fallback(self):
        for args in (
            ("quote",),
            ("--native", "quote"),
            ("--page", "/review", "app.py"),
            ("--sign-in", "app.py"),
            ("--sign-in", "--page", "/private-canary", "app.py"),
        ):
            with self.subTest(args=args):
                error = self.refuse(*args)
                self.assertIn("No desktop display", error)
                self.assertIn("hug web --no-open", error)
                if args[-1] == "quote":
                    self.assertIn("hug web --no-open quote", error)
                self.assertNotIn("private-canary", error)
                for flag in ("--page", "--sign-in"):
                    self.assertEqual(flag in error, flag in args)

    @native
    def test_no_implicit_identity_or_public_fallback(self):
        env = self.enterContext(client("raise AssertionError"))
        self.source.write_text("""import hug

def identify(request):
    open('called','w').close()

@hug.page('/', provide={'_actor': identify})
def home(*, _actor):
    open('called','w').close()
""")
        self.assertIn("--sign-in", self.refuse("--native", "app.py", env=env))
        source = self.source.read_text() + "\ndef quote(x: int): return x\n"
        for exports in ("", "__all__ = []", "__all__ = ['quote']"):
            with self.subTest(exports=exports):
                self.source.write_text(source + exports)
                error = self.refuse("app.py", env=env)
                # An explicitly empty export list also excludes the helper.
                if exports == "__all__ = []":
                    self.assertRegex(error, "public functions|--sign-in")
                else:
                    self.assertIn("--sign-in", error)
        self.source.write_text("""import hug

def update(name: str, *, _actor):
    open('called','w').close()

@hug.page('/')
def home():
    return hug.form(update)
""")
        self.assertIn("access", self.refuse("app.py", env=env).lower())

    @native
    def test_fixed_nonroot_page_explains_selection(self):
        self.source.write_text(
            'import hug\n@hug.page("/review")\ndef review(): open("called", "w").close()\n'
        )
        with client("raise AssertionError") as env:
            self.assertIn("--page", self.refuse("app.py", env=env))

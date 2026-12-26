"""Launch boundaries must hold with or without optional desktop dependencies."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, server_process

QT = importlib.util.find_spec("PySide6") is not None


class DesktopLaunch(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root / "app.py"
        self.source.write_text(
            'open("called", "w").close()\ndef quote(x: int): return x\n'
        )

    def refuse(self, *args, platform="offscreen"):
        env = dict(
            os.environ, HUG_PYTHON=sys.executable, QT_LOGGING_RULES="qt.qpa.plugin=true"
        )
        if platform is None:
            for key in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
                env.pop(key, None)
        else:
            env["QT_QPA_PLATFORM"] = platform
        # The Windows CLI waits for a worker. If that worker is stuck in a
        # native dialog, killing just the CLI leaves captured pipes open.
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
        self.assertNotIn("http://", output.read_text(encoding="utf-8"))
        return stderr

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
                self.assertIn("hug web FILE.py:FUNCTION", explanation)
        self.source.write_text(
            'import hug\nopen("called", "w").close()\n'
            '@hug.page("/")\ndef home(): return hug.text("Hello")\n'
        )
        explanation = self.refuse("app.py")
        self.assertIn("hug[native]", explanation)
        self.assertIn("hug web FILE.py", explanation)
        self.assertNotIn("FILE.py:FUNCTION", explanation)

    @unittest.skipUnless(QT, "requires hug[native]")
    def test_invalid_platform_fails_before_import_without_fallback(self):
        for args in (("quote",), ("--sign-in", "app.py")):
            with self.subTest(args=args):
                error = self.refuse(*args, platform="missing-private-platform")
                self.assertIn("Cannot open a desktop window", error)
                self.assertNotIn("missing-private-platform", error)
                self.assertNotIn("http://", error)

    @unittest.skipUnless(QT, "requires hug[native]")
    def test_working_platform_restores_qt_logging_before_import(self):
        self.source.write_text("""from PySide6.QtCore import QTimer, qInstallMessageHandler
from PySide6.QtWidgets import QApplication

app = QApplication.instance()
assert app.platformName() == "offscreen"
assert qInstallMessageHandler(None) is None
QTimer.singleShot(0, app.quit)

def quote(x: int):
    raise AssertionError("Opening a form must not submit")
""")
        result = subprocess.run(
            [HUG, "ui", "quote"],
            env=dict(
                os.environ,
                HUG_PYTHON=sys.executable,
                QT_QPA_PLATFORM="missing-platform;offscreen",
            ),
            cwd=self.root,
            timeout=10,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result)
        self.assertNotIn("http://", result.stdout)

    @unittest.skipUnless(QT, "requires hug[native]")
    def test_reuse_preserves_application_settings_and_logging(self):
        probe = """from PySide6.QtCore import qInstallMessageHandler, qWarning
from hug import _desktop

seen = []
def log(level, context, message):
    seen.append(message)

previous = qInstallMessageHandler(log)
app = _desktop.initialize("test")
qWarning("after startup")
app.setApplicationName("Existing")
assert _desktop.initialize("test") is app
assert app.applicationName() == "Existing"
qWarning("after reuse")
assert qInstallMessageHandler(previous) is log
assert seen[-2:] == ["after startup", "after reuse"]
"""
        result = subprocess.run(
            [sys.executable, "-IB", "-c", probe],
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
            cwd=self.root,
            timeout=10,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result)

    @unittest.skipUnless(QT, "requires hug[native]")
    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux display detection")
    def test_missing_display_precedes_import(self):
        error = self.refuse("quote", platform=None)
        self.assertIn("No desktop display", error)
        self.assertIn("hug web FILE.py:FUNCTION", error)

    @unittest.skipUnless(not QT or sys.platform.startswith("linux"), "base or Linux")
    def test_recovery_respects_the_selected_desktop_mode(self):
        explicit = self.refuse("--native", "app.py", platform=None)
        self.assertIn("hug web FILE.py:FUNCTION", explicit)
        self.assertNotIn("root @hug.page", explicit)
        self.source.write_text(
            'import hug\nopen("called", "w").close()\n'
            '@hug.page("/review")\ndef review(): return hug.text("Hello")\n'
        )
        application = self.refuse("--native", "app.py", platform=None)
        self.assertIn('root @hug.page("/")', application)
        self.assertIn("hug web FUNCTION", application)
        page = self.refuse("--page", "/review", "app.py", platform=None)
        self.assertIn("hug web --page /review FILE.py", page)
        self.assertNotIn("hug dev", page)
        for selection in ((), ("--page", "/review")):
            signed = self.refuse("--sign-in", *selection, "app.py", platform=None)
            self.assertIn("--sign-in", signed)
            self.assertIn("desktop session", signed)
            self.assertNotIn("hug web", signed)
            self.assertNotIn("hug dev", signed)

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

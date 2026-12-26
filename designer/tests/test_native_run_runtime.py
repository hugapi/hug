"""Trusted native launches through the installed editor's private pipe."""

import importlib.util
import os
import sys
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from threading import Timer
from unittest.mock import patch
from urllib.parse import urlsplit

from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import (
    HUG,
    NAME,
    SCRIPTS,
    SUFFIX,
    Project,
    api,
    protocol_args,
    request,
    server,
    source_argument,
)

QT = importlib.util.find_spec("PySide6") is not None
MARKER = b"""from pathlib import Path
Path("imported").touch()
"""
# These reviewed test modules refuse to create real windows. Use Qt's event
# loop to distinguish an opened window from a process that merely started.
OBSERVE = b"""import os
from pathlib import Path
if os.getenv("QT_QPA_PLATFORM") != "offscreen":
    raise RuntimeError("Expected an isolated offscreen test")
if any(k in os.environ for k in ("STUDIO_TEST_SECRET", "QT_PLUGIN_PATH", "PYTHONPATH", "BROWSER")):
    Path("leaked").touch()
if os.name == "nt":
    # Qt may already have prepended its own DLL directory in hug._worker.
    search = os.environ.get("PATH", "").split(os.pathsep)
    if (str(Path(os.environ["SystemRoot"]) / "System32") not in search
            or "studio-parent-path-canary" in search):
        Path("leaked").touch()
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

app = QApplication.instance() or QApplication([])
Path("imported").touch()
print("private-app-output", flush=True)

app.aboutToQuit.connect(lambda: Path("closed").touch())

def _check():
    if any(w.isVisible() and not w.windowTitle().startswith("Opening ") for w in app.topLevelWidgets()):
        login = app.activeModalWidget()
        if login is not None and login.windowTitle() in ("Sign in", "Sign in to /review"):
            login.rejected.connect(lambda: Path("rejected").touch())
            Path("sign-in").write_text(login.windowTitle())
            if Path("cancel").exists():
                login.reject()
        Path("ready").write_text(str(os.getpid()))
        if Path("quit").exists():
            app.quit()
    else:
        QTimer.singleShot(10, _check)

QTimer.singleShot(0, _check)
"""
FORM = b"""
def calculate_shipping(weight: float, international: bool = False):
    Path("called").touch()
    return weight * (4.50 if international else 1.25)
"""
# Keep the worker busy until Stop has had time to reach the Qt event loop.
PENDING = b"""
def calculate_shipping(weight: float):
    import time
    with Path("working").open("a") as handle:
        handle.write(str(weight))
    deadline = time.monotonic() + 3
    while not Path("release").exists():
        if time.monotonic() >= deadline:
            raise TimeoutError
        time.sleep(0.01)
    return weight * 1.25
"""
SUBMIT = b"""
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QPushButton

def _submit():
    window = next(w for w in app.topLevelWidgets() if w.isVisible())
    result = window.findChild(QPlainTextEdit, "result")
    def _record():
        if result.toPlainText():
            Path("result").write_text(result.toPlainText())
    result.textChanged.connect(_record)
    window.findChild(QLineEdit, "weight").setText("10")
    window.findChild(QPushButton, "submit").click()

QTimer.singleShot(0, _submit)
"""
PAGE = b"""import hug
from rates import calculate_shipping

@hug.page("/")
def home():
    return hug.column(hug.heading("Quotes"), hug.form(calculate_shipping))

@hug.page("/notes")
def notes():
    return hug.heading("Notes")
"""


GUARDED = b"""import hug

def identify(request) -> str:
    Path("identity").touch()
    raise PermissionError

@hug.page("/", provide={"_actor":identify})
def home(*, _actor):
    return hug.heading("Private")
"""


class NativeRun(Project):
    @contextmanager
    def editor(self, name=NAME):
        args = [
            "--source",
            source_argument(self.source),
            "--function",
            name,
            "--hug",
            str(HUG),
            *protocol_args(),
        ]
        with (
            patch.dict(
                os.environ,
                QT_QPA_PLATFORM="offscreen",
                STUDIO_TEST_SECRET="private",
                PATH=os.environ.get("PATH", "")
                + os.pathsep
                + "studio-parent-path-canary",
                QT_PLUGIN_PATH="unused",
                PYTHONPATH="unused",
                BROWSER="unused",
            ),
            Session(SCRIPTS / f"hug-studio{SUFFIX}", args, native=True) as session,
        ):

            def ask(op, *, ok=True, **payload):
                if ok:
                    return session.request(op, **payload)
                with self.assertRaises(StudioError) as err:
                    session.request(op, **payload)
                return str(err.exception)

            yield ask

    def review(self, ask, *, page=False, sign_in=False, route="/"):
        selection = {"target": 0, "revision": ask("open", target=0)["revision"]}
        review = ask("runreview", **selection)
        self.assertEqual(review["kind"], "native")
        self.assertEqual(review["route"], route if page else None)
        self.assertIs(review["sign_in"], sign_in)
        file = Path(review["file"])
        self.assertEqual(file.name, self.source.name)
        self.assertFalse(file.is_absolute())
        self.assertNotIn("..", file.parts)
        if file.parent != Path("."):
            self.assertEqual(file.resolve(), self.source.resolve())
        self.assertNotIn("url", review)
        self.assertNotIn(str(self.project), str(review))
        return selection | {"approval": review["approval"], "trust": True}

    @unittest.skipUnless(
        QT and sys.platform.startswith("linux"), "Requires Linux and Qt"
    )
    def test_default_without_display_is_actionable_and_import_free(self):
        import subprocess

        self.source.write_bytes(MARKER + FORM)
        env = dict(os.environ, HUG_PYTHON=sys.executable)
        for name in ("DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"):
            env.pop(name, None)
        result = subprocess.run(
            [HUG, "design", NAME],
            check=False,
            cwd=self.project,
            env=env,
            timeout=10,
            text=True,
            capture_output=True,
        )
        self.assertGreater(result.returncode, 0)
        self.assertIn("hug design --web", result.stderr)
        self.assertIn("display", result.stderr)
        self.assertFalse(result.stdout)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_approval_single_use_stale_source_settings_and_no_client_paths(self):
        self.source.write_bytes(MARKER + FORM)
        with self.editor() as ask:
            self.assertEqual(ask("runstatus"), {"running": False})
            first = self.review(ask)
            for unknown in (
                {"argv": []},
                {"kind": "dev"},
                {"source": "other.py"},
                {"sign_in": True},
            ):
                ask("run", ok=False, **first, **unknown)
            ask("run", ok=False, **(first | {"trust": False}))
            ask("run", ok=False, **first)
            for bad in ({"revision": "older"}, {"approval": "other"}, {"target": 3}):
                ask("run", ok=False, **(self.review(ask) | bad))
            start = self.review(ask)
            self.settings.write_text('[calculate_shipping]\nbutton="Quote"\n')
            ask("run", ok=False, **start)
            start = self.review(ask)
            self.source.write_bytes(MARKER + FORM + b"# changed\n")
            ask("run", ok=False, **start)
            self.assertEqual(ask("runstatus"), {"running": False})
        self.assertCountEqual(self.project.iterdir(), [self.source, self.settings])

    def test_page_approval_binds_sibling_and_never_substitutes_a_root(self):
        rates = self.project / "rates.py"
        rates.write_bytes(self.original)
        self.source.write_bytes(MARKER + PAGE)
        with self.editor("notes") as ask:
            proposal = self.review(ask, page=True, route="/notes")
            ask("run", ok=False, **proposal, route="/")
            self.source.write_bytes(MARKER + PAGE.replace(b"/notes", b"/other"))
            ask("run", ok=False, **proposal)
        self.source.write_bytes(MARKER + PAGE)
        with self.editor("home") as ask:
            proposal = self.review(ask, page=True)
            rates.write_bytes(self.original + b"# external change\n")
            ask("run", ok=False, **proposal)
        self.assertCountEqual(self.project.iterdir(), [self.source, rates])

    @unittest.skipUnless(QT, "Requires PySide6 with an offscreen platform")
    def test_selected_page_opens_without_substituting_the_public_root(self):
        (self.project / "observer.py").write_bytes(OBSERVE)
        for guarded in (False, True):
            with self.subTest(guarded=guarded):
                source = b'import observer\nfrom pathlib import Path\nimport hug\n@hug.page("/")\ndef root():\n    Path("wrong").touch()\n    return hug.heading("Wrong")\n'
                if guarded:
                    source += GUARDED.replace(b"import hug", b"").replace(
                        b'"/"', b'"/review"'
                    )
                else:
                    source += b'@hug.page("/review")\ndef home():\n    return hug.heading("Selected")\n'
                self.source.write_bytes(source)
                with self.editor("home") as ask:
                    run = self.start(
                        ask,
                        self.review(ask, page=True, sign_in=guarded, route="/review"),
                    )
                    self.ready(ask, run)
                    self.assertEqual((self.project / "sign-in").exists(), guarded)
                    self.assertFalse((self.project / "identity").exists())
                    if guarded:
                        self.assertEqual(
                            (self.project / "sign-in").read_text(), "Sign in to /review"
                        )
                    self.assertFalse((self.project / "wrong").exists())
                    ask("stop", id=run["id"])
                (self.project / "ready").unlink()

    def test_ambiguous_page_never_runs_as_a_standalone_function(self):
        self.source.write_bytes(MARKER + GUARDED + b"\nimport hug\n")
        with self.editor("home") as ask:
            opened = ask("open", target=0)
            self.assertEqual(opened["page"]["route"], "/")
            # Discovery knows this is a page. The provider-aware projection
            # is still opaque, so a form or public launch would be wrong.
            self.assertEqual(opened["page"]["root"]["kind"], "opaque")
            error = ask("runreview", ok=False, target=0, revision=opened["revision"])
            self.assertIn("verified component page", error)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_guarded_root_approval_is_explicit_and_does_not_sign_in(self):
        self.source.write_bytes(MARKER + GUARDED)
        with self.editor("home") as ask:
            proposal = self.review(ask, page=True, sign_in=True)
            ask("run", ok=False, **proposal, sign_in=False)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def guarded(self):
        self.source.write_bytes(
            b"import observer\nfrom pathlib import Path\n" + GUARDED
        )
        (self.project / "observer.py").write_bytes(OBSERVE)

    @unittest.skipUnless(QT, "Requires PySide6 with an offscreen platform")
    def test_guarded_run_opens_login_and_cancel_never_calls_provider(self):
        self.guarded()
        (self.project / "cancel").touch()
        with self.editor("home") as ask:
            self.start(ask, self.review(ask, page=True, sign_in=True))
            deadline = time.monotonic() + 8
            while ask("runstatus")["running"]:
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            self.assertTrue((self.project / "sign-in").exists())
            self.assertFalse((self.project / "identity").exists())

    @unittest.skipUnless(QT and os.name == "posix", "Requires Qt and POSIX SIGINT")
    def test_stop_rejects_open_sign_in_without_calling_provider(self):
        self.guarded()
        with self.editor("home") as ask:
            run = self.start(ask, self.review(ask, page=True, sign_in=True))
            self.ready(ask, run)
            self.assertTrue((self.project / "sign-in").exists())
            self.assertFalse((self.project / "rejected").exists())
            self.assertEqual(ask("stop", id=run["id"]), {"running": False})
            self.assertTrue((self.project / "rejected").exists())
            self.assertFalse((self.project / "identity").exists())

    @unittest.skipUnless(QT and os.name == "posix", "Requires Qt and POSIX SIGINT")
    def test_stop_waits_for_in_flight_result_before_qt_shutdown(self):
        self.source.write_bytes(
            b"import observer\nfrom pathlib import Path\n" + PENDING
        )
        (self.project / "observer.py").write_bytes(OBSERVE + SUBMIT)
        with self.editor() as ask:
            run = self.start(ask, self.review(ask))
            self.ready(ask, run)
            working = self.project / "working"
            deadline = time.monotonic() + 8
            while not working.exists():
                self.assertEqual(ask("runstatus"), run)
                self.assertLess(time.monotonic(), deadline, "Submission never started")
                time.sleep(0.01)
            self.assertFalse((self.project / "result").exists())
            release = Timer(0.5, (self.project / "release").touch)
            release.start()
            try:
                self.assertEqual(ask("stop", id=run["id"]), {"running": False})
            finally:
                release.join()
            self.assertEqual(working.read_text(), "10.0")
            result = self.project / "result"
            self.assertTrue(result.exists(), "Qt exited before displaying the result")
            self.assertEqual(result.read_text(), "12.5")
            self.assertTrue((self.project / "closed").exists())
            self.assertEqual(ask("runstatus"), {"running": False})

    def test_native_editor_serves_web_functions_and_pages(self):
        (self.project / "rates.py").write_bytes(self.original)
        for name, source, label in ((NAME, FORM, "Weight"), ("home", PAGE, "Quotes")):
            self.source.write_bytes(MARKER + source)
            with self.editor(name) as ask:
                selected = {"target": 0, "revision": ask("open", target=0)["revision"]}
                prior = ask("runreview", **selected, surface="native")
                review = ask("runreview", **selected, surface="web")
                self.assertEqual(review["kind"], "web")
                self.assertNotIn("url", review)
                self.assertFalse((self.project / "imported").exists())
                ask("run", **selected, approval=prior["approval"], trust=True, ok=False)
                review = ask("runreview", **selected, surface="web")
                run = ask("run", **selected, approval=review["approval"], trust=True)
                url = urlsplit(run["url"])
                self.assertEqual((url.hostname, url.path), ("127.0.0.1", "/"))
                self.assertIn(label, request(url, "/")[0])
                self.assertFalse((self.project / "called").exists())
                self.assertFalse(ask("stop", id=run["id"])["running"])
                (self.project / "imported").unlink()

    @unittest.skipUnless(QT, "Requires Qt offscreen")
    def test_browser_editor_opens_a_real_desktop_window_for_form_and_page(self):
        (self.project / "rates.py").write_bytes(self.original)
        (self.project / "observer.py").write_bytes(OBSERVE)
        for name, source in ((NAME, FORM), ("home", PAGE)):
            self.source.write_bytes(
                b"import observer\nfrom pathlib import Path\n" + source
            )
            with (
                patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"),
                server(
                    self.project,
                    HUG,
                    "design",
                    "--web",
                    "--no-open",
                    f"file.py:{name}",
                    python=sys.executable,
                ) as url,
            ):

                def ask(op, **payload):
                    return api(url, op, **payload)

                selected = {"target": 0, "revision": ask("open", target=0)["revision"]}
                review = ask("runreview", **selected, surface="native")
                self.assertEqual(review["kind"], "native")
                self.assertFalse((self.project / "imported").exists())
                proposal = dict(selected, approval=review["approval"], trust=True)
                api(url, "run", status=400, **proposal, surface="web")
                run = self.start(ask, proposal)
                self.assertNotIn("url", run)
                self.ready(ask, run)
                self.assertFalse(ask("stop", id=run["id"])["running"])
                for marker in ("ready", "imported"):
                    (self.project / marker).unlink()

    def test_web_form_and_command_bindings_are_not_temporary_native_forms(self):
        for decorator in ('@hug.ui("/quotes")', '@hug.cli("quote")'):
            self.source.write_text(
                "import hug\n"
                + decorator
                + "\ndef calculate_shipping(weight: float): pass\n"
            )
            with self.editor() as ask:
                rev = ask("open", target=0)["revision"]
                ask("runreview", ok=False, target=0, revision=rev)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def start(self, ask, proposal):
        run = ask("run", **proposal)
        self.assertEqual(run["kind"], "native")
        self.assertTrue(run["running"])
        for name in ("approval", "url", "private-app-output"):
            self.assertNotIn(name, str(run))
        return run

    def ready(self, ask, run):
        deadline = time.monotonic() + 8
        marker = self.project / "ready"
        while not marker.exists() or not marker.stat().st_size:
            self.assertEqual(ask("runstatus"), run)
            self.assertLess(time.monotonic(), deadline, "Native window did not appear")
            time.sleep(0.05)
        self.assertFalse((self.project / "called").exists())
        self.assertFalse((self.project / "leaked").exists())
        return int(marker.read_text())

    @unittest.skipUnless(QT, "Requires PySide6 with an offscreen platform")
    def test_live_form_and_root_page_with_scoped_stop_and_session_cleanup(self):
        (self.project / "rates.py").write_bytes(self.original)
        (self.project / "observer.py").write_bytes(OBSERVE)
        for name, source in ((NAME, FORM), ("home", PAGE)):
            self.source.write_bytes(
                b"import observer\nfrom pathlib import Path\n" + source
            )
            with self.editor(name) as ask:
                proposal = self.review(ask, page=name == "home")
                self.assertFalse((self.project / "imported").exists())
                run = self.start(ask, proposal)
                pid = self.ready(ask, run)
                ask("run", ok=False, **proposal)
                ask("stop", ok=False, id="another-window")
                self.assertEqual(ask("runstatus"), run)
                if name == NAME:
                    self.assertEqual(ask("stop", id=run["id"]), {"running": False})
                    ask("run", ok=False, **proposal)
                # For the page, closing the pipe must reap the child.
            if os.name == "posix":
                # Reaping alone also succeeds if studio had to force termination.
                self.assertTrue((self.project / "closed").exists())
                (self.project / "closed").unlink()
                with self.assertRaises(ProcessLookupError):
                    os.kill(pid, 0)
            (self.project / "ready").unlink()
            (self.project / "imported").unlink()

    @unittest.skipUnless(QT, "Requires PySide6 with an offscreen platform")
    def test_normal_exit_and_failed_import_have_distinct_private_status(self):
        self.source.write_bytes(OBSERVE + FORM)
        (self.project / "quit").touch()
        with self.editor() as ask:
            self.start(ask, self.review(ask))
            deadline = time.monotonic() + 8
            while ask("runstatus")["running"]:
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            self.assertTrue((self.project / "ready").exists())
            self.source.write_bytes(b'raise RuntimeError("failure-canary")\n' + FORM)
            self.start(ask, self.review(ask))
            deadline = time.monotonic() + 8
            while True:
                try:
                    status = ask("runstatus")
                except StudioError as error:
                    self.assertIn("native application", str(error))
                    self.assertNotIn("failure-canary", str(error))
                    break
                self.assertTrue(status["running"])
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            self.assertEqual(ask("runstatus"), {"running": False})


if __name__ == "__main__":
    unittest.main()

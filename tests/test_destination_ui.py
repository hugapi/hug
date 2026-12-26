"""Exercise a private operation from a separate installed Qt client."""

import importlib.util
import inspect
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

from test_runtime import HUG, server_process


@contextmanager
def listening(folder, *arguments):
    out = folder / "stdout"
    err = folder / "stderr"
    with server_process(
        [HUG, *arguments],
        cwd=folder,
        env=dict(os.environ, HUG_PYTHON=sys.executable),
        output=out,
        errors=err,
    ) as process:
        deadline = time.monotonic() + 10
        while process.poll() is None and time.monotonic() < deadline:
            if b"\n" in out.read_bytes():
                yield out.read_text().splitlines()[0]
                return
            time.sleep(0.02)
        raise AssertionError(f"Startup failed: {err.read_text()}")


@contextmanager
def destination(operation):
    """Only the serving side may import and run the marked function."""
    # Keep AF_UNIX paths short even when the wheel test directory is long.
    with tempfile.TemporaryDirectory(dir="/tmp") as directory:
        root = Path(directory)
        server, client = root / "server", root / "client"
        server.mkdir()
        client.mkdir()
        endpoint = root / "quote.sock"
        args = [operation, "--on", str(endpoint)]
        mark = (
            'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'
        )
        if operation == "greeting":
            script = 'def greeting(name: str):\n    return f"Hello {name}"\n'
            args.append("--remote-only")
        else:
            project = Path(__file__).resolve().parents[1]
            script = (project / "examples/invariants/file.py").read_text()
        source = mark + script.replace(
            "    return ",
            '    with Path(__file__).with_name("calls").open("a") as log: print("called", file=log)\n    return ',
        )
        (server / "file.py").write_text(source)
        if "--remote-only" not in args:
            (client / "file.py").write_text(source)
        with listening(server, "serve", operation, "--socket", str(endpoint)):
            assert endpoint.is_socket()
            calls = server / "calls"
            assert not calls.exists()
            yield client, args, calls
        assert not (client / "imported").exists()
        assert not (client / "calls").exists()


def _schedule():
    """Drive Qt from the test interpreter, independent of either project."""
    import traceback

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QLabel,
        QLineEdit,
        QPlainTextEdit,
        QPushButton,
    )

    app = QApplication.instance() or QApplication([])

    def drive():
        try:
            assert app.platformName() == "offscreen"
            (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
            submit = window.findChild(QPushButton, "submit")
            result = window.findChild(QPlainTextEdit, "result")
            status = window.findChild(QLabel, "status")
            assert not result.isVisible()

            def enter(field, value):
                field.setFocus()
                field.clear()
                QTest.keyClicks(field, value)
                QTest.keyClick(field, Qt.Key.Key_Return)
                deadline = time.monotonic() + 5
                while not submit.isEnabled() and time.monotonic() < deadline:
                    QTest.qWait(10)
                assert submit.isEnabled()

            if name := window.findChild(QLineEdit, "name"):
                enter(name, "007")
                assert result.toPlainText() == "Hello 007", status.text()
            else:
                weight = window.findChild(QLineEdit, "weight")
                enter(weight, "-1")
                assert weight.text() == "-1" and weight.hasFocus(), status.text()
                assert not result.isVisible()
                enter(weight, "0")
                assert result.toPlainText() == "0.0", status.text()
                window.findChild(QCheckBox, "international").setChecked(True)
                enter(weight, "10")
                assert result.toPlainText() == "45.0", status.text()
            assert result.isVisible()
            window.close()
            print("Qt completed")
            app.quit()
        except Exception:  # noqa: BLE001 - surface callback failures in child stderr
            traceback.print_exc()
            app.exit(1)

    QTimer.singleShot(0, drive)
    return app


@unittest.skipUnless(os.name == "posix", "Unix socket trial")
@unittest.skipUnless(importlib.util.find_spec("PySide6"), "Requires hug[native]")
class DesktopDestination(unittest.TestCase):
    def exercise(self, operation, expected):
        with destination(operation) as (client, args, calls):
            # A remote client must work without importing either application.
            bootstrap = (
                "import sys, time\nfrom hug import _execution\n"
                + inspect.getsource(_schedule)
                + "\napp = _schedule()\nraise SystemExit(_execution.main(sys.argv[1:]))\n"
            )
            result = subprocess.run(
                [sys.executable, "-IB", "-c", bootstrap, "ui", *args],
                cwd=client,
                env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Qt completed", result.stdout, result.stderr)
            self.assertNotIn("http://", result.stdout + result.stderr)
            self.assertEqual(calls.read_text().splitlines(), ["called"] * expected)

    def test_greeting_without_source(self):
        self.exercise("greeting", 1)

    def test_quote_with_reviewed_source(self):
        self.exercise("quote_shipping", 2)

"""Exercise the installed native CLI with offscreen widgets and real shipping functions."""

import importlib.util
import inspect
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from test_runtime import FIXTURE, HUG, request, server_process


def _schedule(case):
    """Run in the temporary package initializer, leaving file.py untouched."""
    import sys
    import traceback
    from pathlib import Path
    from time import monotonic

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QLabel,
        QLineEdit,
        QPlainTextEdit,
        QPushButton,
    )

    app = QApplication.instance() or QApplication([])

    def exercise():
        QTest.qWait(10)
        (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
        weight = window.findChild(QLineEdit, "weight")
        international = window.findChild(QCheckBox, "international")
        button = window.findChild(QPushButton, "submit")
        result = window.findChild(QPlainTextEdit, "result")
        status = window.findChild(QLabel, "status")
        assert weight and international and result and status and button
        assert not international.isChecked() and result.isReadOnly()
        assert not result.isVisible()
        assert not any("WebEngine" in name for name in sys.modules)
        if case == "plain":
            assert button.text() == "Calculate Shipping"
        if case == "express":
            assert window.windowTitle() == "Parcel costs"
            assert weight.accessibleName() == "Weight (kg)"
            assert weight.accessibleDescription() == "Required. Include packaging."
            assert button.text() == "Get quote"
            assert result.accessibleName() == "Quote <USD>"
            assert all(
                label.textFormat() == Qt.TextFormat.PlainText
                for label in window.findChildren(QLabel)
            )

        def submit(*, enter=False):
            if enter:
                weight.setFocus()
                QTest.keyClick(weight, Qt.Key.Key_Return)
            else:
                button.setFocus()
                QTest.keyClick(button, Qt.Key.Key_Space)
            end = monotonic() + 5
            while not button.isEnabled() and monotonic() < end:
                QTest.qWait(5)
            assert button.isEnabled()

        QTest.keyClicks(weight, "bad")
        submit()
        assert weight.hasFocus()
        assert weight.text() == "bad" and weight.accessibleDescription()
        assert not result.isVisible() and not Path("calls").exists()
        weight.selectAll()
        QTest.keyClicks(weight, "10")
        if case == "cancel":
            from hug._desktop import form_widget

            draft = form_widget(
                {
                    "title": "<b>Draft</b>",
                    "fields": [{"name": "weight", "control": "number"}],
                }
            )
            app.processEvents()
            assert app.focusWidget() == weight, "Preview stole keyboard focus"
            assert not draft.findChild(QLineEdit, "weight").isEnabled()
            assert not draft.findChild(QPushButton, "submit").isEnabled()
            heading = draft.findChild(QLabel)
            assert heading.text() == "<b>Draft</b>"
            assert heading.textFormat() == Qt.TextFormat.PlainText
            window.close()
            return
        submit()
        if case in ("failure", "denied"):
            assert not result.isVisible()
            expected = "access" if case == "denied" else "outcome"
            assert expected in status.text().lower()
            assert "failure-canary" not in status.text()
        else:
            assert result.isVisible() and result.toPlainText() == "12.5"
            if case == "express":
                assert weight.accessibleDescription() == "Required. Include packaging."
            QTest.keyClick(international, Qt.Key.Key_Space)
            assert international.isChecked()
            submit()
            assert result.toPlainText() == "45.0"
            speed = window.findChild(QComboBox, "speed")
            if case == "express":
                assert speed.currentText() == "standard"
                QTest.keyClick(speed, Qt.Key.Key_Down)
                assert speed.currentText() == "express"
                submit()
                assert result.toPlainText() == "53.0"
            weight.clear()
            submit(enter=True)
            assert weight.hasFocus()
            assert not result.isVisible() and not result.toPlainText()
        window.close()

    def drive():
        try:
            exercise()
        except Exception:  # noqa: BLE001 - propagate Qt callback failures to the subprocess
            traceback.print_exc()
            app.exit(1)
        else:
            Path("finished").write_text(case)
            app.quit()

    QTimer.singleShot(0, drive)
    return app


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "Requires hug[native]")
class DesktopShipping(unittest.TestCase):
    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="hug desktop "))
        )
        self.package = self.root / "parcel"
        self.package.mkdir()

    def exercise(self, source, case, *args):
        (self.package / "__init__.py").write_text(
            inspect.getsource(_schedule) + f"\n_app = _schedule({case!r})\n"
        )
        module = self.package / "file.py"
        module.write_bytes(source)
        env = dict(
            os.environ,
            HUG_PYTHON=sys.executable,
            QT_QPA_PLATFORM="offscreen",
            PATH="",
            BROWSER="unavailable",
        )
        env.pop("DISPLAY", None)
        env.pop("WAYLAND_DISPLAY", None)
        child = subprocess.run(
            [HUG, "ui", *args],
            cwd=self.root,
            env=env,
            timeout=20,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(child.returncode, 0, child.stderr)
        finished = self.root / "finished"
        self.assertEqual(finished.read_text(), case, child.stderr)
        finished.unlink()
        self.assertEqual(module.read_bytes(), source)
        for hidden in ("http://", "<html", "failure-canary"):
            self.assertNotIn(hidden, child.stdout + child.stderr)

    def test_plain_shipping(self):
        for target in (
            "calculate_shipping",
            "parcel/file.py",
            "parcel/file.py:calculate_shipping",
        ):
            with self.subTest(target=target):
                self.exercise(FIXTURE.read_bytes(), "plain", target)

    def test_express_choice_and_authored_labels(self):
        (self.package / "file.hug.toml").write_text(
            '[calculate_shipping]\ntitle = "Parcel costs"\nbutton = "Get quote"\n'
            'result_label = "Quote <USD>"\n[calculate_shipping.fields.weight]\n'
            'label = "Weight (kg)"\nhint = "Include packaging."\n'
        )
        self.exercise(
            (FIXTURE.parents[1] / "express/file.py").read_bytes(),
            "express",
            "--native",
            "calculate_shipping",
        )

    def test_denial_without_disclosing_details(self):
        self.exercise(
            b"def calculate_shipping(weight: float, international: bool = False):\n"
            b'    raise PermissionError("failure-canary")\n',
            "denied",
            "calculate_shipping",
        )

    def test_invalid_then_close_and_failed_action(self):
        source = b"""def calculate_shipping(weight: float, international: bool = False):
    with open("calls", "a") as log:
        print(weight, file=log)
    raise RuntimeError("failure-canary")
"""
        self.exercise(source, "cancel", "calculate_shipping")
        self.assertFalse((self.root / "calls").exists())
        self.exercise(source, "failure", "calculate_shipping")
        self.assertEqual((self.root / "calls").read_text(), "10.0\n")


class WebShipping(unittest.TestCase):
    def test_explicit_web_shipping(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="hug web ")))
        for example in ("shipping", "express"):
            with self.subTest(example=example):
                source = (FIXTURE.parents[1] / example / "file.py").read_bytes()
                (root / "file.py").write_bytes(source)
                output, errors = root / "stdout", root / "stderr"
                with server_process(
                    [HUG, "ui", "--web", "--no-open", "calculate_shipping"],
                    cwd=root,
                    output=output,
                    errors=errors,
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                ) as child:
                    deadline = time.monotonic() + 10
                    while "\n" not in output.read_text():
                        if child.poll() is not None or time.monotonic() > deadline:
                            self.fail(errors.read_text())
                        time.sleep(0.01)
                    url = urlsplit(output.read_text().splitlines()[0])
                    self.assertEqual((url.scheme, url.hostname), ("http", "127.0.0.1"))
                    status, cookie, page = request(url.netloc)
                    self.assertEqual(status, 200)
                    cases = [
                        ({"weight": "bad"}, None),
                        ({"weight": "10"}, "12.5"),
                        ({"weight": "10", "international": "true"}, "45.0"),
                    ]
                    if example == "express":
                        cases.append((dict(cases[-1][0], speed="express"), "53.0"))
                    for values, answer in cases:
                        token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
                        status, _, page = request(
                            url.netloc,
                            dict(values, _hug_csrf=token),
                            Cookie=cookie.split(";")[0],
                        )
                        if answer is None:
                            self.assertEqual(status, 400)
                        else:
                            self.assertEqual(status, 200)
                            self.assertIn(f'<pre id="hug-result">{answer}</pre>', page)

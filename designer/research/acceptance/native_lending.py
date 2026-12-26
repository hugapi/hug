"""Keep the two tool library desks on one ledger through a native redesign."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QLabel, QPushButton

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tests")]
import native_blog
from test_runtime import HUG, environment, server

BROWSER = [
    os.environ.get("HUG_STUDIO_BROWSER_PYTHON", sys.executable),
    "-IB",
    str(HERE / "native_lending_web.py"),
]
MARKER = b'\nopen(__file__ + ".imported", "w").close()\n'
NAVIGATION = b"""hug.site(
    navigation=[
        ("Checkout", "/"),
        ("Returns", "/returns"),
    ],
)
"""


class Desks(unittest.TestCase):
    # Follow the same installed editor path and replay every reviewed diff.
    wait = native_blog.Journal.wait
    native = native_blog.Journal.native
    command = native_blog.Journal.command
    review = native_blog.Journal.review
    replay = native_blog.Journal.replay
    save = native_blog.Journal.save

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Tool desks "))
        ).resolve()
        self.source = self.root / "library.py"
        self.db = self.root / "loans.sqlite3"
        states = json.loads(subprocess.check_output([*BROWSER, "fixtures"], timeout=10))
        self.states = {k: text.encode() for k, text in states.items()}
        updated = self.states["UPDATED"]
        self.states["RETURNS"] = updated.replace(
            b"            page_size=3,\n            refresh_on=handoff",
            b"            page_size=2,\n            refresh_on=handoff",
        )
        self.states["PAGED"] = updated.replace(b"page_size=3", b"page_size=2")
        self.states["FINAL"] = self.states["PAGED"].replace(
            b"import hug\n", b"import hug\n" + NAVIGATION
        )

    def check(self, name):
        self.assertEqual(self.source.read_bytes(), self.states[name] + MARKER)
        self.assertEqual(self.db.read_bytes(), self.ledger)
        self.assertFalse((self.root / "library.py.imported").exists())

    def browser(self, mode):
        command = "design" if mode == "design" else "ui"
        with server(
            self.root,
            HUG,
            command,
            "--web",
            "--no-open",
            self.source.name,
            python=sys.executable,
        ) as url:
            job = subprocess.run(
                [*BROWSER, mode],
                cwd=self.root,
                env=environment(sys.executable),
                input=url.geturl(),
                text=True,
                capture_output=True,
                timeout=50,
                check=False,
            )
            errors = (
                job.stderr.replace(url.fragment, "[session]")
                if url.fragment
                else job.stderr
            )
            self.assertEqual(job.returncode, 0, errors)

    def approve(self, before, form, after, effects):
        self.check(before)
        button = self.review(form, self.states[after] + MARKER, effects)
        dialog = self.app.activeModalWidget()
        if after == "PER_USE":
            (picker,) = [
                w
                for w in dialog.findChildren(QComboBox)
                if w.accessibleName() == "Affected pages"
            ]
            self.assertEqual(picker.count(), 2)
            for i in range(2):
                picker.setCurrentIndex(i)
                self.app.processEvents()
                labels = [
                    w.text() for w in dialog.findChildren(QLabel) if w.isVisible()
                ]
                count = 2 if "returns" in picker.currentText() else 1
                self.assertEqual(labels.count("Ask the desk lead for help."), count)
                self.assertNotIn("72418", str(labels))
        self.check(before)
        self.save(button)
        self.check(after)

    def notices(self):
        with self.native("checkout") as w:
            w.select("0")
            form = self.command("section")
            form.section.setCurrentIndex(form.section.findData("desk_note"))
            self.assertEqual(form.position.currentData(), 4)
            self.assertIn(
                "without naming a borrower",
                form.inputs["instructions"].accessibleDescription(),
            )
            QTest.keyClicks(form.inputs["title"], "New loan")
            QTest.keyClicks(form.inputs["instructions"], "Use a fresh paper slip.")
            self.approve("ADAPTED", form, "INSERTED", "Place desk_note")
        with self.native("returns") as w:
            w.select("0.1.1")
            form = self.command("edit_section")
            QTest.keyClick(form.choice, Qt.Key.Key_End)
            self.assertIn("Every use", form.choice.currentText())
            self.assertIn("checkout", form.scope.text())
            self.assertIn("returns", form.scope.text())
            QTest.keyClick(form.parameterize, Qt.Key.Key_Space)
            self.assertTrue(form.parameter.hasFocus())
            QTest.keyClicks(form.parameter, "reminder")
            self.approve("INSERTED", form, "PER_USE", "Require reminder")
            w.select("0.1.1")
            form = self.command("edit_section")
            QTest.keyClick(form.choice, Qt.Key.Key_End)
            self.assertIn("This use", form.choice.currentText())
            self.assertEqual(form.text.toPlainText(), "Ask the desk lead for help.")
            form.text.selectAll()
            QTest.keyClicks(form.text, "Attach a note and tell the desk lead.")
            self.approve("PER_USE", form, "UPDATED", "Change reminder only")
            self.shorten("0.3", "handoff", "UPDATED", "RETURNS")

    def shorten(self, key, writer, before, after):
        self.window.select(key)
        form = self.command("options")
        self.assertEqual(form.rows.text(), "3")
        self.assertEqual(form.connection.currentText(), writer + ".success")
        self.assertTrue(form.polling.isChecked())
        self.assertEqual(form.seconds.text(), "30")
        form.rows.selectAll()
        QTest.keyClicks(form.rows, "2")
        self.approve(before, form, after, "Change rows per page")

    def link_desks(self):
        with self.native("checkout"):
            self.shorten("0.2.1", "loan", "RETURNS", "PAGED")
            form = self.command("site")
            for title, path in (("Checkout", "/"), ("Returns", "/returns")):
                form.destination.setCurrentIndex(form.destination.findData(path))
                form.add.click()
                QTest.keyClicks(form.title, title)
            self.approve("PAGED", form, "FINAL", "No permissions change")

    def return_from_studio(self, driver, trusted):
        before = self.db.read_bytes()
        receipt = self.root / "refusal.checked"
        with patch.object(self, "source", driver), self.native("returns") as w:
            self.assertEqual(driver.read_bytes(), trusted)
            w.runner.action.trigger()
            self.wait(lambda: self.app.activeModalWidget())
            dialog = self.app.activeModalWidget()
            self.assertEqual(dialog.windowTitle(), "Run saved Python")
            text = " ".join(w.text() for w in dialog.findChildren(QLabel))
            for part in ("drive.py", "/returns", "imports"):
                self.assertIn(part, text)
            (start,) = [
                b for b in dialog.findChildren(QPushButton) if b.text() == "Run app"
            ]
            self.assertFalse(start.isEnabled())
            self.assertFalse(receipt.exists())
            dialog.findChild(QCheckBox).click()
            start.click()
            self.wait(lambda: not w.runner.busy and not w.runner.process)
            self.assertIsNone(w.runner.failure)
            self.assertTrue(receipt.exists())
        self.assertEqual(self.db.read_bytes(), before)

    def test_lend_revise_and_return(self):
        self.source.write_bytes(self.states["ORIGINAL"])
        self.browser("lend")
        self.ledger = self.db.read_bytes()
        self.source.write_bytes(self.states["ADAPTED"] + MARKER)
        self.notices()
        self.link_desks()
        self.browser("design")
        self.check("FINAL")

        # Strip the import marker before starting either trusted application.
        app = self.states["FINAL"]
        self.source.write_bytes(app)
        driver = self.root / "drive.py"
        observer = (HERE / "native_lending_worker.py").read_bytes()
        trusted = app + b"\n\n" + observer + b"\n\nhug.lifespan(observe)\n"
        driver.write_bytes(trusted)
        self.browser("handoff")
        self.return_from_studio(driver, trusted)
        self.browser("close_loan")
        self.assertEqual(self.source.read_bytes(), app)


if __name__ == "__main__":
    unittest.main()

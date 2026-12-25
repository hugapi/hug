"""Carry Night shift through the installed native and browser editors."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QEvent, QProcess, Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
)

from hug_studio.chooser import Chooser
from hug_studio.desktop import Studio
from hug_studio.session import Session

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
import qt_desktop
import test_manage_runtime
from test_runtime import (
    HUG,
    SUFFIX,
    environment,
    protocol_args,
    request,
    server,
    source_argument,
)

BROWSER = [
    os.environ.get("HUG_STUDIO_BROWSER_PYTHON", sys.executable),
    "-IB",
    str(HERE / "native_blog_web.py"),
]
KEY = Qt.Key


# Test-only instrumentation for a separate trusted CLI launch. Never add this
# to the editable copy. Run only the known application and this observer.
VISIT = b"""

@hug.lifespan
def observe():
    import json
    from pathlib import Path
    from time import monotonic
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton

    app = QApplication.instance() or QApplication([])

    def visit():
        windows = [
            w for w in app.topLevelWidgets() if w.isVisible() and w.inherits("QScrollArea")
        ]
        if not windows:
            QTimer.singleShot(10, visit)
            return
        try:
            window, = windows
            pages = []
            for path in ("/", "/archive", "/about"):
                button = window.findChild(QPushButton, "link." + path)
                if path != "/":
                    button.setFocus()
                    QTest.keyClick(button, Qt.Key.Key_Space)
                    deadline = monotonic() + 4
                    while (
                        button.accessibleDescription() != "Current page"
                        and monotonic() < deadline
                    ):
                        QTest.qWait(10)
                pages.append([
                    button.accessibleName(), button.accessibleDescription(),
                    window.windowTitle(),
                    [w.text() for w in window.findChildren(QLabel) if w.isVisible()],
                ])
            Path("pages.json").write_text(json.dumps(pages), encoding="utf-8")
        finally:
            app.exit(0)

    QTimer.singleShot(0, visit)
    yield
"""


class Journal(unittest.TestCase):
    wait = qt_desktop.Desktop.wait
    replay = test_manage_runtime.ManageRuntime.replay

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Night shift "))
        ).resolve()
        self.source = self.root / "app.py"
        self.fixture = json.loads(
            subprocess.check_output([*BROWSER, "fixtures"], timeout=10)
        )
        self.states = {
            name: text.encode() for name, text in self.fixture["states"].items()
        }
        self.source.write_bytes((HERE / "blog/app.py").read_bytes())

    def check(self, state):
        self.assertEqual(list(self.root.iterdir()), [self.source])
        self.assertEqual(self.source.read_bytes(), self.states[state])

    @contextmanager
    def native(self, page="archive"):
        args = [
            "--source",
            source_argument(self.source),
            "--hug",
            str(HUG),
            *protocol_args(),
        ]
        with Session(
            HUG.with_name("hug-studio" + SUFFIX), args, native=True
        ) as session:
            w = self.window = Studio(session)
            picker = QTimer(w)
            deadline = time.monotonic() + 5
            failed = False

            def choose():
                nonlocal failed

                # Chooser.exec() runs a nested event loop. Bound it here,
                # since the outer wait cannot time out while exec is active.
                dialog = w.findChild(Chooser)
                if dialog is None or not dialog.isVisible():
                    return
                if dialog.search.isEnabled() and dialog.search.hasFocus():
                    QTest.keyClicks(dialog.search, page)
                    QTest.keyClick(dialog.search, KEY.Key_Return)
                    if not dialog.isVisible():
                        picker.stop()
                        return
                elif time.monotonic() < deadline:
                    return
                picker.stop()
                failed = True
                dialog.reject()

            picker.timeout.connect(choose)
            picker.start(15)
            w.show()
            try:
                self.wait(lambda: failed or (w.draft and not w.pending))
                self.assertFalse(
                    failed, f"Could not select {page!r} in the project chooser"
                )
                self.assertEqual(w.draft.opened["name"], page)
                yield w
            finally:
                picker.stop()
                w.watch.stop()
                w.preview_timer.stop()
                w.hide()
                w.pool.waitForDone()
                w.deleteLater()
                self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def browser(self, mode):
        # Playwright can use another Python. Both editors still use the exact
        # same installed hug and hug studio. Keep the Qt event loop running.
        with server(
            self.root,
            HUG,
            "design",
            "--web",
            "--no-open",
            "app.py",
            python=sys.executable,
        ) as url:
            job = QProcess()
            job.setWorkingDirectory(str(self.root))
            job.start(BROWSER[0], [*BROWSER[1:], mode])
            self.assertTrue(job.waitForStarted(5000))
            job.write(url.geturl().encode())
            job.closeWriteChannel()
            deadline = time.monotonic() + 60
            while job.state() != QProcess.ProcessState.NotRunning:
                if time.monotonic() > deadline:
                    job.kill()
                    job.waitForFinished(5000)
                    self.fail("Browser did not finish")
                QTest.qWait(15)
            errors = bytes(job.readAllStandardError()).decode(errors="replace")
            self.assertEqual(job.exitStatus(), QProcess.ExitStatus.NormalExit)
            self.assertEqual(
                job.exitCode(), 0, errors.replace(url.fragment, "[session]")
            )

    def command(self, kind):
        action = self.window.commands[kind]
        self.assertTrue(action.isEnabled())
        action.trigger()
        self.wait(lambda: self.app.activeModalWidget())
        return self.app.activeModalWidget()

    def review(self, form, expected, note):
        before = self.source.read_bytes()
        self.assertTrue(
            form.review.isEnabled(),
            form.problem.text() if hasattr(form, "problem") else form.status.text(),
        )
        form.review.click()
        self.wait(lambda: not self.window.pending and self.app.activeModalWidget())
        dialog = self.app.activeModalWidget()
        self.assertIsNot(dialog, form, form.review_error.text())
        panels = {
            field.accessibleName(): field
            for field in dialog.findChildren(QPlainTextEdit)
        }
        diff = panels["Python changes"]
        self.assertTrue(diff.isReadOnly())
        self.assertIn(note, panels["Access and effects"].toPlainText())
        self.assertEqual(self.replay(before, diff.toPlainText()), expected)
        self.assertEqual(self.source.read_bytes(), before)
        save = dialog.findChild(QDialogButtonBox).button(
            QDialogButtonBox.StandardButton.Save
        )
        self.assertFalse(save.isEnabled())
        dialog.findChild(QCheckBox).click()
        self.assertTrue(save.isEnabled())
        return save

    def save(self, button):
        button.click()
        self.wait(
            lambda: (
                not self.window.pending
                and not self.window.saving
                and not self.window.loading
            )
        )

    def attach(self):
        form = self.command("attach")
        self.assertTrue(form.path.isReadOnly())
        form.heading.setText("November notebook")
        form.name.setText("archive")
        form.route.setText("/archive")
        self.assertFalse(form.review.isEnabled())
        QTest.keyClick(form.access, KEY.Key_Down)
        self.assertEqual(form.access.currentData(), "public")
        self.save(self.review(form, self.states["ATTACHED"], "No access provider"))
        self.check("ATTACHED")
        self.assertEqual(self.window.draft.opened["name"], "archive")

    def add_entry(self, index, expected):
        form = self.command("section")
        self.assertFalse(form.review.isEnabled())
        QTest.keyClick(form.section, KEY.Key_Down)
        self.assertEqual(form.section.currentData(), "entry")
        self.assertIn("no account", form.summary.text())
        self.assertEqual(form.position.currentData(), index + 1)
        values = self.fixture["entries"][index]
        for key, value in zip(("headline", "dateline", "story"), values, strict=True):
            form.inputs[key].setPlainText(value)
        button = self.review(form, self.states[expected], "Place entry")
        sample = self.app.activeModalWidget()
        with self.subTest(preview=index):
            texts = [item.text() for item in sample.findChildren(QLabel)]
            for text in values:
                self.assertIn(text, texts)
        self.save(button)
        self.check(expected)

    def first_site(self):
        form = self.command("site")
        form.classic.click()
        form.spacing.setCurrentIndex(form.spacing.findData("spacious"))
        for label, path in self.fixture["menu"]:
            form.destination.setCurrentIndex(form.destination.findData(path))
            form.add.click()
            self.assertTrue(form.title.hasFocus())
            QTest.keyClicks(form.title, label)
        self.save(self.review(form, self.states["EDITION"], "No permissions change"))
        self.check("EDITION")

    def rename_menu(self):
        form = self.command("site")
        form.links.setCurrentItem(form.links.topLevelItem(1))
        self.assertEqual(form.title.text(), "November")
        form.title.setText("Earlier notes")
        return form

    def check_archive(self, label):
        canvas = self.window.canvas
        menu = canvas.findChild(QLabel, "siteNavigation")
        self.assertEqual(menu.text(), f"Journal   ·   {label}   ·   About")
        self.assertEqual(menu.textFormat(), Qt.TextFormat.PlainText)
        labels = canvas.findChildren(QLabel)
        texts = [item.text() for item in labels]
        self.assertEqual(texts.count(self.fixture["credit"]), 2)
        self.assertIn(self.fixture["revision"], texts)
        for headline, _, _ in self.fixture["entries"]:
            [title] = [item for item in labels if item.text() == headline]
            self.assertEqual(title.textFormat(), Qt.TextFormat.PlainText)
            self.assertEqual(title.font().styleHint(), QFont.StyleHint.Serif)

    def visit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "app.py").write_bytes(self.states["REDESIGN"] + VISIT)
            subprocess.run(
                [HUG, "ui", "--native", "app.py"],
                cwd=root,
                env=environment(sys.executable),
                check=True,
                timeout=15,
            )
            pages = json.loads((root / "pages.json").read_text(encoding="utf-8"))
        self.assertEqual([p[0] for p in pages], ["Journal", "Earlier notes", "About"])
        self.assertEqual(pages[0][2], "Night shift | Orchard journal")
        for (_, active, _, texts), count in zip(pages, (1, 2, 0), strict=True):
            self.assertEqual(active, "Current page")
            self.assertEqual(texts.count(self.fixture["credit"]), count)
        self.assertIn(self.fixture["entries"][1][0], pages[1][3])
        self.assertIn(self.fixture["revision"], pages[1][3])

    def test_journal(self):
        with self.native("about") as w:
            self.attach()
            self.add_entry(0, "EARLY")
            self.add_entry(1, "LATE")
            self.first_site()
            form = self.rename_menu()
            stale = self.states["EDITION"].replace(b'"November",', b'"Earlier notes",')
            save = self.review(form, stale, "No permissions change")
            revision = w.draft.opened["revision"]
            self.browser("revise_in_browser")
            self.check("CREDITED")
            self.save(save)
            self.assertTrue(form.isVisible())
            self.assertIn("changed", form.review_error.text())
            self.assertEqual(form.title.text(), "Earlier notes")
            self.check("CREDITED")
            QTest.keyClick(form, KEY.Key_Escape)
            self.wait(lambda: w.draft.opened["revision"] != revision and not w.pending)
            self.check_archive("November")
            fresh = self.rename_menu()
            fresh.accent.setText("#175348")
            fresh.typography.setCurrentIndex(fresh.typography.findData("serif"))
            fresh.spacing.setCurrentIndex(fresh.spacing.findData("compact"))
            self.save(
                self.review(fresh, self.states["REDESIGN"], "No permissions change")
            )
            self.check("REDESIGN")
            self.check_archive("Earlier notes")
        with self.native():
            self.check_archive("Earlier notes")
        self.browser("reopen")
        self.check("REDESIGN")

        # Launch only after comparing all bytes with the trusted fixture.
        self.visit()
        with server(self.root, HUG, "dev", "app.py", python=sys.executable) as url:
            archive = request(url, "/archive")[0]
            self.assertIn("Moths &amp; &lt;moonlight&gt;", archive)
            self.assertIn(self.fixture["revision"], archive)
            self.assertEqual(archive.count(self.fixture["credit"]), 2)
            self.assertEqual(request(url)[0].count(self.fixture["credit"]), 1)
            self.assertNotIn(self.fixture["credit"], request(url, "/about")[0])


if __name__ == "__main__":
    unittest.main()

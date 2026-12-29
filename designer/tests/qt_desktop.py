"""Installed desktop checks. Use an isolated Qt offscreen display."""

import os
import subprocess
import sys
import sysconfig
import tempfile
import time
import unittest
from pathlib import Path

from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
)

from hug_studio.desktop import Studio
from hug_studio.session import Session

BIN = Path(sysconfig.get_path("scripts"))
SUFFIX = ".exe" if os.name == "nt" else ""
CLI = BIN / ("hug" + SUFFIX)
ROOT = Path(__file__).resolve().parents[2]
MARKER = b'from pathlib import Path\nPath(__file__).with_name("imported").touch()\n'


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication(["studio-test"])

    def wait(self, predicate):
        until = time.monotonic() + 6
        while time.monotonic() < until:
            self.app.processEvents()
            if predicate():
                return
            QTest.qWait(15)
        self.fail(self.window.statusBar().currentMessage())

    @staticmethod
    def retire(window):
        # Tests bypass closeEvent to avoid an interactive discard prompt.
        # Stop polling before the temporary session and its actions go away.
        window.watch.stop()
        window.preview_timer.stop()
        window.runner.timer.stop()
        window.pool.waitForDone()
        window.hide()
        window.deleteLater()

    def open(self, example, name):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_runtime import source_argument

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "file.py"
        data = (
            example
            if isinstance(example, bytes)
            else (ROOT / "examples" / example).read_bytes()
        )
        imports = b"from hug import store"
        self.original = (
            data.replace(imports, imports + b"\n" + MARKER)
            if imports in data
            else MARKER + data
        )
        self.path.write_bytes(self.original)
        tag = subprocess.check_output([CLI, "--protocol"], text=True).strip()
        args = [
            "--source",
            source_argument(self.path),
            "--function",
            name,
            "--hug",
            str(CLI),
            "--hug-protocol",
            tag,
        ]
        self.session = self.enterContext(
            Session(BIN / ("hug-studio" + SUFFIX), args, native=True)
        )
        w = self.window = Studio(self.session)
        w.show()
        self.addCleanup(Desktop.retire, w)
        self.wait(lambda: w.draft and w.selection)
        self.assertFalse((root / "imported").exists())
        self.assertFalse(
            any(
                "WebEngine" in o.metaObject().className()
                for o in w.findChildren(QObject)
            )
        )
        self.assertFalse(any("WebEngine" in name for name in sys.modules))
        return w

    def type_text(self, key, text):
        box = self.window.inspector.widget().findChild(QLineEdit, "prop-" + key)
        self.assertIsNotNone(box)
        box.setFocus()
        box.selectAll()
        QTest.keyClicks(box, text)
        self.wait(
            lambda: not self.window.preview_timer.isActive() and not self.window.pending
        )

    def review(self, value, accept=True):
        w = self.window
        w.review_action.trigger()
        self.wait(lambda: self.app.activeModalWidget() is not None)
        dialog = self.app.activeModalWidget()
        try:
            diff = dialog.findChild(QPlainTextEdit)
            self.assertIn(value, diff.toPlainText())
            self.assertTrue(diff.isReadOnly())
            buttons = dialog.findChild(QDialogButtonBox)
            self.assertTrue(
                buttons.button(QDialogButtonBox.StandardButton.Cancel).isDefault()
            )
        except BaseException:
            dialog.reject()
            raise
        if accept:
            buttons.button(QDialogButtonBox.StandardButton.Save).click()
        else:
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
        self.wait(lambda: not w.saving)

    def project(self, root):
        args = [
            "--project",
            str(root),
            "--hug",
            str(CLI),
            "--hug-protocol",
            subprocess.check_output([CLI, "--protocol"], text=True).strip(),
        ]
        self.session = self.enterContext(Session(BIN / ("hug-studio" + SUFFIX), args))
        w = self.window = Studio(self.session)
        w.show()
        self.addCleanup(Desktop.retire, w)
        return w

    def test_typed_function_recovery_and_location(self):
        from PySide6.QtWidgets import QCheckBox, QLabel

        from hug_studio.recovery import Recovery

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        stage = root / (".guibuilder-" + "a" * 32 + ".tmp")
        stage.write_bytes(b"opaque data")
        w = self.project(root)
        self.wait(lambda: isinstance(self.app.activeModalWidget(), Recovery))
        self.assertFalse(w.function_action.isEnabled())
        guide = self.app.activeModalWidget()
        self.assertIn(stage.name, guide.steps.toPlainText())
        self.assertNotIn("opaque data", guide.steps.toPlainText())
        backup = Path(self.enterContext(tempfile.TemporaryDirectory())) / stage.name
        stage.rename(backup)
        guide.refresh.click()
        self.wait(w.function_action.isEnabled)
        w.function_action.trigger()
        dialog = self.app.activeModalWidget()
        dialog.primary.click()
        self.wait(lambda: dialog.steps.currentIndex() == 1)
        dialog.acknowledge.click()
        dialog.primary.click()
        self.wait(lambda: w.draft and not w.pending)
        path = root / "actions.py"
        original = path.read_bytes()
        self.assertIn(b"raise NotImplementedError", original)
        self.assertIn(
            "Implement calculate_shipping at line 6", w.statusBar().currentMessage()
        )
        w.source_action.trigger()
        self.wait(lambda: self.app.activeModalWidget() is not None)
        source = self.app.activeModalWidget()
        location = source.findChild(QLineEdit)
        self.assertEqual(location.text(), "actions.py:6")
        self.assertTrue(location.isReadOnly())
        note = location.accessibleDescription()
        self.assertIn("raise NotImplementedError", note)
        self.assertIn("save the file", note)
        self.assertTrue(
            any(
                item.isVisible() and item.text() == note
                for item in source.findChildren(QLabel)
            )
        )
        source.reject()
        for removing in (True, False):
            w.reverse_function.trigger()
            self.wait(lambda: self.app.activeModalWidget() is not None)
            review = self.app.activeModalWidget()
            review.findChild(QCheckBox).click()
            review.findChild(QDialogButtonBox).button(
                QDialogButtonBox.StandardButton.Save
            ).click()
            self.wait(lambda: not w.saving and not w.pending)
            self.assertEqual(path.exists(), not removing)
        self.assertEqual(path.read_bytes(), original)
        revised = original.replace(
            b") -> float:", b"    express: bool = False,\n) -> float:"
        ).replace(b"raise NotImplementedError", b"return weight * 1.25")
        path.write_bytes(revised)
        w.reverse_function.trigger()
        self.wait(lambda: not w.saving and not w.pending)
        self.assertIsNone(self.app.activeModalWidget())
        self.assertEqual(path.read_bytes(), revised)
        self.assertEqual(backup.read_bytes(), b"opaque data")
        w.poll()
        self.wait(lambda: not w.pending and "body_line" not in w.draft.opened)
        self.assertNotIn("Implement", w.statusBar().currentMessage())
        w.source_action.trigger()
        self.wait(lambda: self.app.activeModalWidget() is not None)
        source = self.app.activeModalWidget()
        self.assertEqual(source.findChild(QLineEdit).text(), "actions.py:1")
        self.assertFalse(source.findChild(QLineEdit).accessibleDescription())
        self.assertFalse(
            any(
                "NotImplementedError" in item.text()
                for item in source.findChildren(QLabel)
            )
        )
        source.reject()

        from hug_studio.new_page import NewPage

        w.new_action.trigger()
        self.wait(lambda: isinstance(self.app.activeModalWidget(), NewPage))
        page = self.app.activeModalWidget()
        page.writer.setCurrentText("calculate_shipping · actions.py")
        self.assertIn(
            "calculate_shipping(weight, international, express)",
            page.summary.toPlainText(),
        )
        page.reject()
        self.assertEqual(path.read_bytes(), revised)

    def test_function_and_page(self):
        from PySide6.QtWidgets import QCheckBox

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        w = self.project(root)
        self.wait(w.function_action.isEnabled)
        # A layout pass on the empty project can overflow every command
        # into More before the toolbar appears after the first save.
        w.toolbar.resize(120, 40)
        w.toolbar.arrange()
        self.assertIn(w.runner.action, w.toolbar.more.menu().actions())
        w.function_action.trigger()
        dialog = self.app.activeModalWidget()
        dialog.pair.click()
        dialog.page.path.setText("shipping.py")
        dialog.primary.click()
        self.wait(lambda: dialog.steps.currentIndex() == 1)
        self.assertFalse(list(root.iterdir()))
        dialog.acknowledge.click()
        dialog.primary.click()
        self.wait(lambda: w.draft and not w.pending)
        self.assertEqual(w.draft.opened["name"], "calculate_shipping")
        self.assertTrue(w.runner.action.isEnabled())
        self.assertNotIn(w.runner.action, w.toolbar.more.menu().actions())
        self.assertIn("Implement calculate_shipping", w.statusBar().currentMessage())
        contents = {p.name: p.read_bytes() for p in root.iterdir()}
        self.assertEqual(set(contents), {"actions.py", "shipping.py"})
        self.assertEqual(w.draft.opened["body_line"], 6)
        for removing in (True, False):
            w.reverse_function.trigger()
            self.wait(lambda: self.app.activeModalWidget() is not None)
            review = self.app.activeModalWidget()
            checkbox = review.findChild(QCheckBox)
            self.assertIn("both", checkbox.text())
            changes = next(
                c.toPlainText()
                for c in review.findChildren(QPlainTextEdit)
                if c.accessibleName() == "Python changes"
            )
            self.assertIn("actions.py", changes)
            self.assertIn("shipping.py", changes)
            checkbox.click()
            review.findChild(QDialogButtonBox).button(
                QDialogButtonBox.StandardButton.Save
            ).click()
            self.wait(lambda: not w.saving and not w.pending)
            self.assertEqual(
                {p.name: p.read_bytes() for p in root.iterdir()},
                {} if removing else contents,
            )

        self.assertEqual(w.draft.opened["name"], "calculate_shipping")
        self.assertEqual(w.draft.opened["body_line"], 6)

    def test_public_page(self):
        from PySide6.QtWidgets import QCheckBox

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        w = self.project(root)
        self.wait(lambda: w.new_action.isEnabled())
        path = root / "app.py"

        def decide(save):
            self.wait(lambda: self.app.activeModalWidget() is not None)
            review = self.app.activeModalWidget()
            changes = review.findChildren(QPlainTextEdit)
            self.assertTrue(any("Neighborhood" in x.toPlainText() for x in changes))
            confirm = review.findChild(QDialogButtonBox).button(
                QDialogButtonBox.StandardButton.Save
            )
            self.assertFalse(confirm.isEnabled())
            if save:
                review.findChild(QCheckBox).click()
                confirm.click()
            else:
                review.reject()
            self.wait(lambda: not w.saving and not w.pending)

        for save in (False, True):
            self.assertFalse(path.exists())
            if not save:
                w.new_action.trigger()
                self.wait(lambda: self.app.activeModalWidget() is not None)
                form = self.app.activeModalWidget()
                form.heading.setText("Neighborhood")
            else:
                self.assertIs(self.app.activeModalWidget(), form)
                self.assertEqual(form.heading.text(), "Neighborhood")
            form.preview.click()
            decide(save)

        original = path.read_bytes()
        self.assertIn(b"Neighborhood", original)
        self.assertEqual(w.draft.opened["name"], "home")
        w.reverse_action.trigger()
        decide(True)
        self.assertFalse(path.exists())
        w.reverse_action.trigger()
        decide(True)
        self.assertEqual(path.read_bytes(), original)

    def test_reopened_placeholder_warns_before_either_run_without_import(self):
        from PySide6.QtWidgets import QCheckBox, QLabel

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        path = root / "quote.py"
        path.write_bytes(
            MARKER + b"def shipping(weight: float):\n    raise NotImplementedError\n"
        )
        w = self.project(root)
        self.wait(lambda: w.draft and not w.pending)
        self.assertNotIn("body_line", w.draft.opened)
        for action in (w.runner.action, w.runner.web_action):
            action.trigger()
            self.wait(lambda: self.app.activeModalWidget() is not None)
            dialog = self.app.activeModalWidget()
            labels = [item.text() for item in dialog.findChildren(QLabel)]
            self.assertTrue(
                any(
                    "quote.py" in label and "NotImplementedError on line 4" in label
                    for label in labels
                ),
                labels,
            )
            self.assertFalse(dialog.findChild(QCheckBox).isChecked())
            dialog.reject()
            self.wait(lambda: not w.runner.busy)
            self.assertFalse((root / "imported").exists())

    def test_installed_extension_panels(self):
        from hug.extensions import Kind, inventory

        panels = sorted(
            (h for h in inventory()[0] if h.kind == Kind.PANEL),
            key=lambda h: (h.distribution, h.name),
        )
        if not panels:
            self.skipTest("Install a distribution declaring a Studio panel")
        w = self.open("shipping/file.py", "calculate_shipping")
        before = set(sys.modules)
        w.panels_action.trigger()
        self.wait(lambda: self.app.activeModalWidget() is not None)
        dialog = self.app.activeModalWidget()
        from PySide6.QtWidgets import QComboBox

        choice = dialog.findChild(QComboBox)
        self.assertEqual(choice.count(), len(panels))
        for index, hook in enumerate(panels):
            choice.setCurrentIndex(index)
            content = dialog.findChild(QPlainTextEdit).toPlainText()
            self.assertTrue(content)
            self.assertNotIn("Panel unavailable", content)
            self.assertIn(hook.description, content)
            self.assertNotIn(hook.target.split(":")[0], set(sys.modules) - before)
        dialog.reject()
        self.assertFalse(self.path.with_name("imported").exists())

    def test_extension_panel(self):
        from unittest.mock import patch

        from hug import extensions

        w = self.open("shipping/file.py", "calculate_shipping")
        target = "demo.tools:review"
        hooks = [
            extensions.Hook("demo", kind, "review", target)
            for kind in (
                extensions.Kind.PANEL,
                extensions.Kind.DOCS,
                extensions.Kind.MCP,
            )
        ]
        with (
            patch.object(extensions, "inventory", return_value=(hooks, [])),
            patch.object(
                extensions, "documentation", return_value={"review": "<b>Plain</b>"}
            ),
            patch.object(extensions.Hook, "load", side_effect=AssertionError),
        ):
            self.app.processEvents()
            QTest.keyClick(w, Qt.Key.Key_F8)
            self.wait(lambda: self.app.activeModalWidget() is not None)
            dialog = self.app.activeModalWidget()
            text = dialog.findChild(QPlainTextEdit)
            self.assertTrue(text.isReadOnly())
            self.assertIn("<b>Plain</b>", text.toPlainText())
            self.assertIn("mcp · review", text.toPlainText())
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
            self.wait(lambda: self.app.activeModalWidget() is None)
            hooks.clear()
            w.panels_action.trigger()
            self.wait(lambda: self.app.activeModalWidget() is not None)
            dialog = self.app.activeModalWidget()
            self.assertIn(
                "No extension panels", dialog.findChild(QPlainTextEdit).toPlainText()
            )
            dialog.reject()
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertFalse(self.path.with_name("imported").exists())

    def test_studio_artwork(self):
        w = self.open("shipping/file.py", "calculate_shipping")
        self.assertFalse(w.windowIcon().pixmap(32, 32).isNull())
        logo = w.toolbar.brand.findChild(QLabel)
        self.assertFalse(logo.pixmap().isNull())
        self.assertEqual(w.toolbar.brand.toolTip(), "embrace simplicity.")

    def test_native_run(self):
        from unittest.mock import patch

        from PySide6.QtWidgets import QCheckBox, QMessageBox, QPushButton

        w = self.open("shipping/file.py", "calculate_shipping")
        marker = self.path.parent / "imported"

        def review(approve, stale=False):
            w.runner.action.trigger()
            self.wait(lambda: self.app.activeModalWidget() is not None)
            dialog = self.app.activeModalWidget()
            self.assertEqual(dialog.windowTitle(), "Run saved Python")
            start = next(
                b for b in dialog.findChildren(QPushButton) if b.text() == "Run app"
            )
            self.assertFalse(start.isEnabled())
            self.assertFalse(marker.exists())
            if approve:
                dialog.findChild(QCheckBox).click()
                if stale:
                    self.path.write_bytes(self.original + b"# external revision\n")
                start.click()
            else:
                dialog.reject()
            self.wait(lambda: not w.runner.busy)

        review(False)
        review(True, True)
        self.assertFalse(marker.exists())
        self.assertIsNone(w.runner.process)
        w.reload()
        self.wait(lambda: not w.pending)
        review(True)
        self.wait(lambda: marker.exists() and w.runner.process)
        self.assertFalse(w.function_action.isEnabled())
        with patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes
        ):
            w.runner.action.trigger()
        self.wait(lambda: not w.runner.busy and w.runner.process is None)
        self.assertTrue(w.function_action.isEnabled())

    def test_web_address_is_bound_to_the_approved_loopback_route(self):
        from hug_studio.desktop import _web_address

        base = "http://127.0.0.1:49122"
        self.assertEqual(_web_address(base + "/", None), base + "/")
        route = "/quotes/box-size"
        self.assertEqual(_web_address(base + route, route), base + route)
        for url in (
            None,
            "https://127.0.0.1:49122/",
            "http://127.0.0.1:80/",
            "http://127.0.0.1:65536/",
            "http://127.0.0.1:08080/",
            "http://localhost:49122/",
            base + "@example.org/",
            base + "/other",
            base + "/#token",
            base + "/?name=x",
            base + "/\n",
        ):
            with self.subTest(url=url):
                self.assertIsNone(_web_address(url, "/"))
        for path in ("//example.org", "/../other", "/a/./b", "/%2F", "/a\\b"):
            self.assertIsNone(_web_address(base + path, path))

    def web_review(self, w):
        from PySide6.QtWidgets import QCheckBox, QLabel

        run = w.runner
        self.assertTrue(run.web_action.isEnabled())
        self.assertTrue(run.link.isHidden())
        run.web_action.trigger()
        self.wait(lambda: self.app.activeModalWidget() is not None)
        review = self.app.activeModalWidget()
        self.assertEqual(review.windowTitle(), "Run local web app")
        words = " ".join(item.text() for item in review.findChildren(QLabel))
        for term in (
            "imports",
            "permissions",
            "change files",
            "127.0.0.1",
            "local users",
        ):
            self.assertIn(term, words)
        self.assertFalse((self.path.parent / "imported").exists())
        self.assertFalse(run.action.isEnabled())
        self.assertFalse(run.web_action.isEnabled())
        consent = review.findChild(QCheckBox)
        start = review.findChild(QDialogButtonBox).button(
            QDialogButtonBox.StandardButton.Save
        )
        self.assertEqual(start.text(), "Run web app")
        self.assertFalse(start.isEnabled())
        self.wait(consent.hasFocus)
        QTest.keyClick(consent, Qt.Key.Key_Space)
        self.assertTrue(start.isEnabled())
        for _ in range(2):
            QTest.keyClick(self.app.focusWidget(), Qt.Key.Key_Tab)
            if start.hasFocus():
                break
        self.assertTrue(start.hasFocus())
        return start, words

    def test_web_run_consent_stale_review_and_expired_link(self):
        from unittest.mock import patch

        w = self.open("shipping/file.py", "calculate_shipping")
        run = w.runner
        browser = self.enterContext(patch("hug_studio.desktop.QDesktopServices"))
        menu = next(
            action.menu()
            for action in w.menuBar().actions()
            if action.text().replace("&", "") == "File"
        )
        self.assertIn(run.web_action, menu.actions())
        self.type_text("label", "Draft")
        self.assertFalse(run.web_action.isEnabled())
        w.undo_action.trigger()
        self.wait(lambda: run.web_action.isEnabled() and not w.pending)
        start, text = self.web_review(w)
        self.assertIn("selected form", text)
        QTest.keyClick(start, Qt.Key.Key_Escape)
        self.wait(lambda: not run.busy)
        self.assertIsNone(run.process)

        start, _ = self.web_review(w)
        self.path.write_bytes(self.original + b"# changed externally\n")
        QTest.keyClick(start, Qt.Key.Key_Space)
        self.wait(lambda: not run.busy and not w.pending)
        self.assertIsNone(run.process)
        self.assertTrue(run.link.isHidden())
        w.reload()
        self.wait(lambda: not w.pending and run.web_action.isEnabled())

        start, _ = self.web_review(w)
        QTest.keyClick(start, Qt.Key.Key_Space)
        self.wait(lambda: run.url and not w.pending)
        self.assertRegex(run.url, r"^http://127\.0\.0\.1:[0-9]+/$")
        # Exit between the last status update and activation of the displayed link.
        run.timer.stop()
        self.session.request("stop", id=run.process)
        w.activateWindow()
        run.link.setFocus()
        self.wait(run.link.hasFocus)
        QTest.keyClick(run.link, Qt.Key.Key_Space)
        self.wait(lambda: not run.busy and run.process is None)
        browser.openUrl.assert_not_called()
        self.assertTrue(run.link.isHidden())

    def check_web_route(self, example, name, route, scope):
        from unittest.mock import patch

        from PySide6.QtWidgets import QMessageBox

        w = self.open(example, name)
        run = w.runner
        browser = self.enterContext(patch("hug_studio.desktop.QDesktopServices"))
        with patch.object(self.session, "request", wraps=self.session.request) as pipe:
            start, words = self.web_review(w)
            self.assertIn("Page address  " + route, words)
            for term in scope:
                self.assertIn(term, words)
            QTest.keyClick(start, Qt.Key.Key_Space)
            self.wait(lambda: run.url and not run.busy)
        calls = {call.args[0]: call.kwargs for call in pipe.call_args_list}
        self.assertEqual(calls["runreview"]["surface"], "web")
        self.assertEqual(set(calls["run"]), {"target", "revision", "approval", "trust"})
        self.assertTrue(calls["run"]["trust"])
        self.assertTrue((self.path.parent / "imported").exists())
        self.assertFalse(run.web_action.isEnabled())
        self.assertEqual(run.action.text(), "Stop app")
        self.assertRegex(run.url, r"^http://127\.0\.0\.1:[0-9]+" + route + "$")
        browser.openUrl.assert_not_called()
        self.assertTrue(run.link.isVisible())
        self.assertEqual(run.link.accessibleDescription(), run.url)
        w.activateWindow()
        run.link.setFocus()
        self.wait(run.link.hasFocus)
        QTest.keyClick(run.link, Qt.Key.Key_Space)
        self.wait(lambda: browser.openUrl.called)
        browser.openUrl.assert_called_once()
        self.assertEqual(browser.openUrl.call_args.args[0].toString(), run.url)
        with patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes
        ):
            run.action.trigger()
        self.wait(lambda: not run.busy and run.process is None)
        self.assertTrue(run.link.isHidden())
        self.assertIsNone(run.url)
        self.assertTrue(run.web_action.isEnabled())
        self.assertEqual(run.action.text(), "Run app")

    def test_web_page_review_scopes_the_server_to_pages_and_assets(self):
        self.check_web_route(
            "board/board.py", "home", "/", ("pages and mounted assets", "Restart")
        )

    def test_registered_web_form_discloses_reloading_and_other_routes(self):
        self.check_web_route(
            "timer/timer.py",
            "seconds",
            "/timer",
            (
                "all registered routes",
                "automatically reloads",
                "without another prompt",
            ),
        )

    def compare(self):
        w = self.window
        w.poll()
        self.wait(lambda: w.conflict and not w.pending)
        self.assertTrue(w.compare_action.isEnabled())
        w.compare_action.trigger()
        self.wait(lambda: self.app.activeModalWidget() is not None)
        d = self.app.activeModalWidget()
        self.assertEqual(d.windowTitle(), "Compare with disk")
        return d

    def reapply(self, dialog):
        from PySide6.QtWidgets import QPushButton

        apply = next(
            b
            for b in dialog.findChildren(QPushButton)
            if b.text() == "Reapply and review"
        )
        apply.click()
        self.wait(
            lambda: not self.window.pending and self.app.activeModalWidget() is not None
        )
        review = self.app.activeModalWidget()
        self.assertEqual(review.windowTitle(), "Review changes")
        return review

    def test_compare_merges_distinct_fields_and_reviews_conflicts(self):
        from PySide6.QtWidgets import QLabel

        w = self.open("shipping/file.py", "calculate_shipping")
        self.type_text("label", "My weight")
        toml = self.path.with_suffix(".hug.toml")
        disk = b'[calculate_shipping]\nbutton="Send"\n[calculate_shipping.fields.weight]\nlabel="External" # keep\n'
        toml.write_bytes(disk)
        dialog = self.compare()
        self.assertTrue(
            any("fields.weight.label" in l.text() for l in dialog.findChildren(QLabel))
        )
        dialog.reject()
        self.assertTrue(w.conflict)
        self.assertTrue(w.draft.dirty)
        review = self.reapply(self.compare())
        self.assertEqual(toml.read_bytes(), disk)
        self.assertIn("My weight", review.findChild(QPlainTextEdit).toPlainText())
        review.reject()
        self.wait(lambda: not w.saving)
        self.assertEqual(w.draft.overrides["button"], "Send")
        w.undo_action.trigger()
        self.wait(lambda: not w.pending and not w.preview_timer.isActive())
        self.assertFalse(w.draft.dirty)
        self.assertEqual(w.rows["weight"].text(0), "External")
        w.redo_action.trigger()
        self.wait(lambda: not w.pending and not w.preview_timer.isActive())
        self.review("My weight")
        self.assertEqual(toml.read_bytes(), disk.replace(b"External", b"My weight"))
        self.assertFalse((self.path.parent / "imported").exists())

    def test_compare_layout_rechecks_paths_and_rejects_second_change(self):
        w = self.open("board/board.py", "home")
        w.select("0.0")
        self.type_text("text", "Local draft")
        self.path.write_bytes(b"# changed\n" + self.original)
        dialog = self.compare()
        disk = self.original.replace(b"Post board", b"External")
        self.path.write_bytes(disk)
        dialog.accept()
        self.wait(lambda: not w.pending)
        self.assertTrue(w.conflict)
        self.assertEqual(w.rows["0.0"].text(0), "Local draft")
        blocked = self.compare()
        self.assertFalse(
            any(
                b.text() == "Reapply and review"
                for b in blocked.findChild(QDialogButtonBox).buttons()
            )
        )
        blocked.reject()
        updated = b"# changed again\n" + self.original
        self.path.write_bytes(updated)
        review = self.reapply(self.compare())
        self.assertEqual(self.path.read_bytes(), updated)
        review.findChild(QDialogButtonBox).button(
            QDialogButtonBox.StandardButton.Save
        ).click()
        self.wait(lambda: not w.saving and not w.pending)
        self.assertEqual(
            self.path.read_bytes(), updated.replace(b"Post board", b"Local draft")
        )
        self.assertFalse((self.path.parent / "imported").exists())

    def test_welcome_keyboard_actions_and_cancel_keep_project_empty(self):
        from PySide6.QtWidgets import QLabel

        from hug_studio.new_function import NewFunction
        from hug_studio.new_page import NewPage

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        w = self.project(root)
        self.wait(lambda: w.ready and w.welcome.isVisible())
        self.assertTrue(w.welcome.buttons[0].hasFocus())
        self.assertFalse(w.toolbar.isVisible())
        self.assertFalse(w.search.isVisible())
        for width in (1180, 940, 510):
            w.resize(width, 600)
            QTest.qWait(20)
            for item in w.welcome.findChildren(QLabel):
                if item.wordWrap() and item.isVisible():
                    self.assertGreaterEqual(
                        item.height(), item.heightForWidth(item.width()), item.text()
                    )
        new_function, new_page, _ = w.welcome.buttons
        for button, kind, key in (
            (new_function, NewFunction, Qt.Key.Key_Return),
            (new_page, NewPage, Qt.Key.Key_Enter),
            (new_function, NewFunction, Qt.Key.Key_Space),
            (new_page, NewPage, Qt.Key.Key_Space),
        ):
            button.setFocus()
            QTest.keyClick(button, key)
            self.wait(lambda kind=kind: isinstance(self.app.activeModalWidget(), kind))
            QTest.keyClick(self.app.activeModalWidget(), Qt.Key.Key_Escape)
            self.wait(lambda: not w.pending and self.app.activeModalWidget() is None)
            self.assertEqual(list(root.iterdir()), [])

    def test_narrow_command_menu_preserves_actions(self):
        w = self.open("shipping/file.py", "calculate_shipping")
        for width in (1180, 800, 510, 1180):
            w.resize(width, 650)
            QTest.qWait(25)
            overflow = w.toolbar.more.menu().actions()
            for button, wrapper in w.toolbar.buttons:
                action = button.defaultAction()
                self.assertTrue(action.isVisible())
                self.assertEqual(wrapper.isVisible(), action not in overflow)
                if action in (w.review_action, w.runner.action) and width >= 800:
                    self.assertTrue(button.isVisible())
            if width <= 800:
                self.assertTrue(w.toolbar.more.isVisible())
                self.assertIn(w.reload_action, overflow)
        self.assertFalse((self.path.parent / "imported").exists())

    def test_follow_success_connection_without_running_actions(self):
        from PySide6.QtWidgets import QPushButton

        w = self.open("board/board.py", "home")
        w.select("0.1")
        writer = w.canvas._handles["0.1"][1]
        table = w.canvas._handles["0.2"][1]
        self.assertEqual(table.property("effect"), "refresh_on")

        def follow(key):
            button = w.inspector.widget().findChild(QPushButton, "connection-" + key)
            self.assertIsNotNone(button)
            button.setFocus()
            QTest.keyClick(button, Qt.Key.Key_Space)
            self.wait(lambda: w.selection == key)
            self.assertTrue(w.tree.hasFocus())
            self.assertFalse(w.draft.dirty)

        follow("0.2")
        self.assertEqual(writer.property("effect"), "refresh_on")
        self.assertFalse(table.property("effect"))
        follow("0.1")
        w.select("0.0")
        self.assertFalse(table.property("effect"))
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_connections_only_follow_unambiguous_binding(self):
        from hug_studio.canvas import _connections

        def form(binding):
            return {"kind": "form", "target": "send", "binding": binding}

        def reader(effect):
            return {
                "kind": "table",
                "target": "recent",
                "properties": {effect: {"value": "second.success"}},
            }

        page = {
            "kind": "column",
            "children": [
                form("first"),
                {"kind": "row", "children": [form("second"), reader("invalidate_on")]},
                reader("refresh_on"),
            ],
        }
        self.assertEqual(
            _connections(page),
            {
                "0.1.0": {"0.1.1": "invalidate_on", "0.2": "refresh_on"},
                "0.1.1": {"0.1.0": "invalidate_on"},
                "0.2": {"0.1.0": "refresh_on"},
            },
        )
        page["children"].append(form("second"))
        self.assertEqual(_connections(page), {})

    def test_layer_clipboard_cancel_copy_move_and_stale_source(self):
        from PySide6.QtWidgets import QCheckBox

        w = self.open("board/board.py", "home")
        original = self.original
        self.assertFalse(w.clip.paste.isEnabled())

        def key(name):
            w.activateWindow()
            w.tree.setFocus()
            self.wait(w.tree.hasFocus)
            QTest.keyClick(w.tree, name, Qt.ControlModifier)
            self.app.processEvents()

        def check_review(save):
            self.wait(lambda: self.app.activeModalWidget() is not None)
            review = self.app.activeModalWidget()
            changes = next(
                a
                for a in review.findChildren(QPlainTextEdit)
                if a.accessibleName() == "Python changes"
            )
            self.assertIn("Post board", changes.toPlainText())
            self.assertEqual(self.path.read_bytes(), original)
            if save:
                review.findChild(QCheckBox).click()
                review.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
            else:
                review.reject()
            self.wait(lambda: not w.saving and not w.loading and not w.pending)

        w.select("0.0")
        key(Qt.Key_X)
        self.assertFalse(w.clip.paste.isEnabled())
        w.select("0.2")
        key(Qt.Key_V)
        check_review(False)
        self.assertEqual(self.path.read_bytes(), original)
        # Offscreen Qt leaves no window active after closing a modal.
        self.assertIs(w.focusWidget(), w.tree)
        w.activateWindow()
        self.wait(w.tree.hasFocus)
        QTest.keyClick(w.tree, Qt.Key_Escape)
        self.assertIsNone(w.clip.source)
        w.select("0.0")
        key(Qt.Key_C)
        w.select("0")
        key(Qt.Key_V)
        check_review(True)
        self.assertEqual(self.path.read_bytes().count(b"Post board"), 2)
        self.assertIsNone(w.clip.source)
        w.select("0.0")
        key(Qt.Key_C)
        w.select("0.1")
        self.assertTrue(w.clip.paste.isEnabled())
        disk = self.path.read_bytes() + b"# external\n"
        self.path.write_bytes(disk)
        key(Qt.Key_V)
        self.wait(lambda: not w.saving and not w.pending)
        self.assertIsNone(self.app.activeModalWidget())
        self.assertEqual(self.path.read_bytes(), disk)
        self.assertFalse((self.path.parent / "imported").exists())

    def test_web_round_trip(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_runtime import api, server

        w = self.open("shipping/file.py", "calculate_shipping")
        # Accessibility clients replace text without generating a key event.
        w.inspector.widget().findChild(QLineEdit, "prop-label").setText("Native mass")
        self.wait(
            lambda: (
                w.review_action.isEnabled()
                and not w.preview_timer.isActive()
                and not w.pending
            )
        )
        self.review("Native mass")
        with server(
            self.path.parent,
            CLI,
            "design",
            "--web",
            "--no-open",
            "file.py:calculate_shipping",
            python=sys.executable,
        ) as url:
            doc = api(url, "open", target=0)
            self.assertIn("Native mass", doc["html"])
            edits = doc["overrides"]
            edits["fields"]["weight"]["label"] = "Web mass"
            draft = {"target": 0, "revision": doc["revision"], "overrides": edits}
            review = api(url, "review", **draft)
            api(url, "save", digest=review["digest"], **draft)
        self.wait(lambda: w.rows["weight"].text(0) == "Web mass")
        self.assertFalse(w.draft.dirty)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertFalse((self.path.parent / "imported").exists())

    def drop(self, w, key, target, after):
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDragMoveEvent, QDropEvent

        class Move(QDragMoveEvent):
            def source(self):
                return w.tree

        class Drop(QDropEvent):
            def source(self):
                return w.tree

        tree = w.tree
        row = tree.visualItemRect(w.rows[target])
        point = row.center()
        point.setY(row.bottom() - 1 if after else row.top() + 1)
        args = (
            point,
            Qt.DropAction.CopyAction,
            QMimeData(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        tree._moving = key
        try:
            external = QDragMoveEvent(*args)
            tree.dragMoveEvent(external)
            self.assertFalse(external.isAccepted())
            tree.dragMoveEvent(Move(*args))
            self.assertTrue(tree.guide.isVisible())
            drop = Drop(*args)
            tree.dropEvent(drop)
            self.assertTrue(drop.isAccepted())
            self.assertFalse(tree.guide.isVisible())
        finally:
            tree._moving = None

    def test_move_form_field(self):
        w = self.open("shipping/file.py", "calculate_shipping")
        w.tree.setFocus()
        QTest.keyClick(w.tree, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
        self.wait(
            lambda: (
                w.tree.topLevelItem(1).data(0, Qt.ItemDataRole.UserRole)
                == "international"
            )
        )
        self.assertTrue(w.draft.dirty)
        self.drop(w, "weight", "international", False)
        self.wait(
            lambda: w.tree.topLevelItem(1).data(0, Qt.ItemDataRole.UserRole) == "weight"
        )
        self.assertFalse(w.draft.dirty)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_move_on_board(self):
        from PySide6.QtWidgets import QCheckBox

        w = self.open("board/board.py", "home")

        def approve(save):
            self.wait(lambda: self.app.activeModalWidget() is not None)
            dialog = self.app.activeModalWidget()
            changes = next(
                c.toPlainText()
                for c in dialog.findChildren(QPlainTextEdit)
                if c.accessibleName() == "Python changes"
            )
            self.assertIn("composer", changes)
            if save:
                dialog.findChild(QCheckBox).click()
                dialog.findChild(QDialogButtonBox).button(
                    QDialogButtonBox.StandardButton.Save
                ).click()
            else:
                dialog.reject()
            self.wait(lambda: not w.saving and not w.pending)

        w.select("0.1")
        w.tree.setFocus()
        QTest.keyClick(w.tree, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
        approve(False)
        self.assertEqual(self.path.read_bytes(), self.original)
        handles = w.canvas._handles
        source = handles["0.1"][1]
        target = handles["0.0"][1]
        point = target.rect().center()
        point.setY(8)
        end = source.mapFromGlobal(target.mapToGlobal(point))
        QTest.mousePress(source, Qt.LeftButton)
        QTest.mouseMove(source, end)
        self.assertTrue(w.canvas.guide.isVisible())
        QTest.mouseRelease(source, Qt.LeftButton, pos=end)
        approve(False)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.drop(w, "0.1", "0.2", True)
        approve(True)
        moved = self.path.read_bytes()
        self.assertGreater(
            moved.index(b"        composer,"), moved.index(b"hug.table(")
        )
        self.assertIn(b"refresh_on=composer.success", moved)
        w.reverse_page.trigger()
        approve(True)
        self.assertEqual(self.path.read_bytes(), self.original)
        w.reverse_page.trigger()
        approve(True)
        self.assertEqual(self.path.read_bytes(), moved)
        self.assertFalse((self.path.parent / "imported").exists())

    def test_page_commands(self):
        from PySide6.QtWidgets import QCheckBox

        w = self.open("board/board.py", "home")

        def command(kind):
            action = w.commands[kind]
            self.assertTrue(action.isEnabled(), kind)
            action.trigger()
            self.wait(lambda: self.app.activeModalWidget() is not None)
            return self.app.activeModalWidget()

        def approve(dialog, expected, removing=False):
            self.wait(
                lambda: (
                    self.app.activeModalWidget()
                    and self.app.activeModalWidget() is not dialog
                )
            )
            review = self.app.activeModalWidget()
            diff = next(
                c.toPlainText()
                for c in review.findChildren(QPlainTextEdit)
                if c.accessibleName() == "Python changes"
            )
            self.assertIn(expected, diff)
            review.findChild(QCheckBox).click()
            review.findChild(QDialogButtonBox).button(
                QDialogButtonBox.StandardButton.Save
            ).click()
            self.wait(lambda: not w.saving and not w.pending)
            self.assertEqual(expected in self.path.read_text(), not removing)

        w.select("0.2")
        table = command("options")
        table.rows.setText("32")
        table.review.click()
        approve(table, "page_size=32")
        w.select("0.1")
        form = command("options")
        form.focus.setCurrentIndex(0)
        form.review.click()
        approve(form, "focus_on_success", removing=True)
        self.assertNotIn("focus_on_success", self.path.read_text())
        w.select("0")
        text = command("insert")
        text.kind.setCurrentIndex(text.kind.findData("text"))
        text.text.setText("Fictional messages only")
        text.review.click()
        approve(text, "Fictional messages only")
        address = command("route")
        address.route.setText("/news")
        address.accept()
        approve(address, "/news")
        self.assertIn("refresh_on=composer.success", self.path.read_text())
        self.assertFalse((self.path.parent / "imported").exists())

    def test_wrapping_and_rows(self):
        from PySide6.QtWidgets import QComboBox

        w = self.open("shipping/file.py", "calculate_shipping")
        self.path.write_bytes(self.original.replace(b"weight: float", b"weight: str"))
        w.reload()
        self.wait(lambda: not w.loading)
        rows = w.inspector.widget().findChild(QComboBox, "prop-rows")
        rows.setCurrentIndex(rows.findData(6))
        self.wait(lambda: not w.preview_timer.isActive() and not w.pending)
        self.assertIsNotNone(w.canvas.findChild(QPlainTextEdit, "weight"))
        w.select("@result")
        wrap = w.inspector.widget().findChild(QComboBox, "prop-wrap_result")
        wrap.setCurrentIndex(1)
        self.review("wrap_result = false")
        self.assertIn("rows = 6", self.path.with_suffix(".hug.toml").read_text())

    def test_terminal_close_respects_an_existing_handler(self):
        import signal
        from unittest.mock import Mock

        from hug_studio.desktop import terminal_close

        handler = Mock()
        saved = signal.signal(signal.SIGINT, handler)
        try:
            with terminal_close(self):
                self.assertIs(signal.getsignal(signal.SIGINT), handler)
            self.assertIs(signal.getsignal(signal.SIGINT), handler)
        finally:
            signal.signal(signal.SIGINT, saved)

    def test_interrupt_uses_close_checks_and_preserves_canceled_draft(self):
        import signal
        from unittest.mock import patch

        from PySide6.QtWidgets import QMessageBox

        from hug_studio.desktop import terminal_close

        w = self.open("shipping/file.py", "calculate_shipping")
        self.type_text("label", "Parcel mass")
        previous = signal.getsignal(signal.SIGINT)
        with (
            terminal_close(w),
            patch.object(
                QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel
            ) as prompt,
        ):
            signal.raise_signal(signal.SIGINT)
            self.wait(lambda: prompt.called)
            self.assertTrue(w.isVisible())
            self.assertTrue(w.draft.dirty)
            self.assertEqual(w.rows["weight"].text(0), "Parcel mass")
            self.assertFalse(self.path.with_suffix(".hug.toml").exists())
            w.undo_action.trigger()
            self.wait(lambda: not w.draft.dirty)
            signal.raise_signal(signal.SIGINT)
            self.wait(lambda: not w.isVisible())
        self.assertIs(signal.getsignal(signal.SIGINT), previous)

    def test_named_untyped_input_is_raw_text_without_changing_python(self):
        w = self.open(b'def greeting(name): return f"Hello {name}!"\n', "greeting")
        self.assertEqual(w.selection, "name")
        labels = [item.text() for item in w.inspector.widget().findChildren(QLabel)]
        self.assertIn("Unknown", labels)
        self.assertTrue(any("raw text" in text.lower() for text in labels))
        self.type_text("label", "Who")
        self.review("Who")
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertFalse((self.path.parent / "imported").exists())
        self.assertEqual(
            self.path.with_suffix(".hug.toml").read_text(),
            '[greeting.fields.name]\nlabel = "Who"\n',
        )

    def test_shipping(self):
        w = self.open("shipping/file.py", "calculate_shipping")
        self.assertEqual(w.selection, "weight")
        self.type_text("label", "Parcel mass")
        self.assertEqual(w.rows["weight"].text(0), "Parcel mass")
        w.undo_action.trigger()
        self.wait(lambda: w.rows["weight"].text(0) == "Weight")
        w.redo_action.trigger()
        self.wait(lambda: w.rows["weight"].text(0) == "Parcel mass")
        toml = self.path.with_suffix(".hug.toml")
        field = w.inspector.widget().findChild(QLineEdit, "prop-label")
        self.wait(field.isVisible)
        field.setFocus()
        self.wait(lambda: w.focusWidget() is field)
        self.review("Parcel mass", False)
        self.wait(
            lambda: (
                w.focusWidget() is not None
                and w.focusWidget().objectName() == "prop-label"
            )
        )
        self.assertFalse(toml.exists())
        self.review("Parcel mass")
        self.assertIn("Parcel mass", toml.read_text())
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertFalse(w.draft.dirty)
        self.assertFalse((self.path.parent / "imported").exists())

    def test_board(self):
        w = self.open("board/board.py", "home")
        w.select("0.0")
        self.type_text("text", "Neighborhood board")
        self.review("Neighborhood board")
        changed = self.original.replace(b"Post board", b"Neighborhood board")
        self.assertEqual(self.path.read_bytes(), changed)
        self.path.write_bytes(changed.replace(b"Neighborhood board", b"Spring board"))
        self.wait(lambda: w.rows["0.0"].text(0) == "Spring board")
        w.select("0.0")
        self.type_text("text", "Local draft")
        self.path.write_bytes(changed)
        self.wait(lambda: w.conflict)
        self.assertFalse(w.review_action.isEnabled())
        self.assertTrue(w.draft.dirty)
        self.assertEqual(self.path.read_bytes(), changed)
        self.assertFalse((self.path.parent / "imported").exists())


if __name__ == "__main__":
    unittest.main()

"""Keyboard-only browsing on the native editor pipe."""

import os
import sys
import sysconfig
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from hug_studio.library import LibraryForm, LibraryWindow
from hug_studio.session import Session

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_library_runtime
from test_library_runtime import build, snapshot
from test_runtime import HUG, SCRIPTS, SUFFIX, Project, protocol_args, source_argument


class NativeLibrary(Project):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def ready(self, failed=False):
        for _ in range(500):
            if self.window.job is None:
                break
            QTest.qWait(10)
        self.assertIsNone(self.window.job)
        if failed:
            self.assertIsNone(self.window.data)
        else:
            self.assertIsNotNone(
                self.window.data, self.window.statusBar().currentMessage()
            )

    def open(self, f):
        self.addCleanup(self.check_source, f, snapshot(f.source))
        return self.at(f.source)

    def at(self, folder, target="parcel_ledger.calculate_shipping", kind="project"):
        root = source_argument(folder)
        session = self.enterContext(
            Session(
                SCRIPTS / ("hug-studio" + SUFFIX),
                [
                    "--project",
                    root,
                    "--library",
                    target,
                    "--library-root",
                    root,
                    "--library-kind",
                    kind,
                    "--hug",
                    str(HUG),
                    *protocol_args(),
                ],
                native=True,
            )
        )
        self.window = w = LibraryWindow(session)
        self.addCleanup(self.close_window)
        w.show()
        self.ready()
        return w

    def check_source(self, f, before):
        self.assertEqual(snapshot(f.source), before)
        self.assertEqual(f.imports() + f.calls(), [])

    def close_window(self):
        # Never leave a modal confirmation awaiting a person on test failure.
        w = self.window
        if dialog := QApplication.activeModalWidget():
            dialog.reject()
        with patch.object(w.runner, "confirm_stop", return_value=True):
            w.close()

    def wait(self, done):
        for _ in range(1200):
            self.app.processEvents()
            if done():
                return
            QTest.qWait(10)
        self.fail(self.window.statusBar().currentMessage())

    def press(self, button):
        self.assertTrue(button.isEnabled() and button.isVisible())
        button.setFocus()
        QTest.keyClick(button, Qt.Key_Space)
        self.wait(lambda: not self.window.pending)

    def form(self, surface):
        w = self.window
        if surface == "native":
            QTest.keyClick(w.search, Qt.Key_Return, Qt.ControlModifier)
        else:
            w.runner.web_action.trigger()
        dialog = QApplication.activeModalWidget()
        self.assertIsInstance(dialog, LibraryForm)
        self.assertEqual(dialog.surface, surface)
        self.assertFalse(dialog.start.isVisible() or dialog.start.isEnabled())
        return dialog

    def review_quote(self, surface):
        d = self.form(surface)
        self.assertEqual(d.choices["weight"].currentIndex(), -1)
        self.assertIsNone(d.choices["international"].currentData())
        self.press(d.review)
        self.assertIn("weight", d.problem.text())
        d.choices["weight"].setCurrentText("float")
        self.press(d.review)
        self.assertFalse(d.approve.isChecked() or d.start.isEnabled())
        text = d.summary.toPlainText()
        self.assertIn("parcel_ledger.calculate_shipping", text)
        self.assertIn("parcel_ledger.rates.parcel.quote", text)
        self.assertIn("international default · False", text)
        self.assertIn("inferred bool", text)
        self.assertIn("weight · float", text)
        self.assertIn("network", text)
        return d

    def stop(self):
        w = self.window
        with patch.object(w.runner, "confirm_stop", return_value=False):
            w.runner.action.trigger()
        self.assertTrue(w.runner.process)
        with patch.object(w.runner, "confirm_stop", return_value=True):
            w.runner.action.trigger()
        self.wait(lambda: not w.pending)
        self.assertFalse(w.runner.process or w.runner.url)
        self.assertFalse(w.runner.running.isVisible())
        self.assertEqual(w.session.request("runstatus"), {"running": False})

    def test_review_back_cancel_and_changed_alias_deny_import(self):
        f = build(self.project)
        w = self.open(f)
        d = self.review_quote("native")
        self.press(d.approve)
        self.press(d.back)
        self.assertEqual(d.choices["weight"].currentText(), "float")
        self.press(d.review)
        self.assertFalse(d.approve.isChecked() or d.start.isEnabled())
        QTest.keyClick(d, Qt.Key_Escape)
        self.assertFalse(w.runner.busy or w.runner.process)
        d = self.review_quote("web")
        path = f.package / "rates/parcel.py"
        before = path.read_bytes()
        try:
            path.write_bytes(before + b"\n# Changed after review\n")
            self.press(d.approve)
            self.press(d.start)
            self.assertFalse(w.runner.process or w.runner.url)
            self.assertIn("refresh", w.statusBar().currentMessage().lower())
        finally:
            path.write_bytes(before)

    def test_native_start_is_distinct_from_submission(self):
        f = build(self.project)
        before = snapshot(f.source)
        w = self.at(f.source)
        d = self.review_quote("native")
        self.assertEqual(f.imports(), [])
        self.assertIn("desktop", d.summary.toPlainText())
        self.press(d.approve)
        self.press(d.start)
        self.assertTrue(w.runner.process, w.statusBar().currentMessage())
        self.wait(lambda: "parcel_ledger.rates.parcel" in f.imports())
        self.assertIsNone(w.runner.url)
        self.assertFalse(w.runner.web_action.isEnabled())
        self.assertIn("calculate_shipping", w.runner.running.accessibleName())
        self.stop()
        self.assertEqual(f.calls(), [])
        self.assertEqual(snapshot(f.source), before)

    def test_declared_types_are_fixed_and_variadic_functions_are_refused(self):
        f = build(self.project)
        (f.package / "pricing.py").write_text(
            "def quote(weight:float): return weight\n"
            "def combine(*weights): return sum(weights)\n"
        )
        w = self.open(f)
        w.search.setText("pricing")
        QTest.keyClick(w.search, Qt.Key_Return)
        self.ready()
        w.search.setText("quote")
        d = self.form("native")
        self.assertNotIn("weight", d.choices)
        self.press(d.review)
        self.assertIn("weight · float", d.summary.toPlainText())
        QTest.keyClick(d, Qt.Key_Escape)
        w.search.setText("combine")
        d = self.form("web")
        d.choices["weights"].setCurrentText("int")
        self.press(d.review)
        self.assertIn("Variadic", d.problem.text())
        self.assertFalse(d.start.isVisible() or d.approve.isVisible())
        QTest.keyClick(d, Qt.Key_Escape)

    def test_web_runs_only_reviewed_form_and_checks_submission(self):
        f = build(self.project)
        before = snapshot(f.source)
        w = self.at(f.source)
        d = self.review_quote("web")
        self.assertIn("127.0.0.1", d.summary.toPlainText())
        self.assertEqual(f.imports(), [])
        self.press(d.approve)
        self.press(d.start)
        self.assertTrue(w.runner.url, w.statusBar().currentMessage())
        self.assertEqual(w.runner.link.accessibleDescription(), w.runner.url)
        app = urlsplit(w.runner.url)
        self.assertEqual(app.hostname, "127.0.0.1")
        with patch(
            "hug_studio.desktop.QDesktopServices.openUrl", return_value=True
        ) as visit:
            self.press(w.runner.link)
            self.assertEqual(visit.call_args.args[0].toString(), w.runner.url)
        self.assertEqual(f.calls(), [])
        response = test_library_runtime.Library.submit(
            self, app, {"weight": "10", "international": "true"}
        )
        self.assertEqual(response, "45.0")
        self.assertEqual(f.calls(), ["parcel_ledger.rates.parcel.quote"])
        process = w.runner.process
        status = w.session.request("runstatus")
        w.runner.status(status | {"id": "someone-else"}, None)
        self.assertFalse(w.runner.url or w.runner.link.isVisible())
        self.assertEqual(w.runner.process, process)
        self.stop()
        self.assertEqual(snapshot(f.source), before)

    def test_compiled_member_needs_explicit_parameter_name_and_type(self):
        shared = sysconfig.get_config_var("DESTSHARED")
        root = Path(shared) if shared else Path(sys.base_prefix) / "DLLs"
        if not any(root.glob("math.*")):
            self.skipTest("A separate compiled math module is unavailable.")
        w = self.at(root, "math.sqrt", "stdlib")
        d = self.form("web")
        self.assertEqual(w.current()["evidence"], "unverified")
        self.assertEqual(len(d.manual), 1)
        name, choice = d.manual[0]
        self.assertFalse(name.text() or choice.currentData())
        self.press(d.review)
        self.assertIn("name", d.problem.text())
        name.setText("x")
        self.press(d.review)
        self.assertIn("type", d.problem.text())
        choice.setCurrentText("float")
        self.press(d.review)
        self.assertIn("x · float", d.summary.toPlainText())
        self.assertIn("cannot verify", d.summary.toPlainText())
        self.press(d.approve)
        self.press(d.start)
        self.assertTrue(w.runner.url, w.statusBar().currentMessage())
        self.assertEqual(
            test_library_runtime.Library.submit(
                self, urlsplit(w.runner.url), {"x": "9"}
            ),
            "3.0",
        )
        self.stop()

    def test_search_reexport_and_browse(self):
        w = self.open(build(self.project))
        self.assertIn("parcel_ledger.rates.parcel.quote", w.details.toPlainText())
        self.assertIn("float", w.details.toPlainText())
        self.assertIn("Inferred type · bool", w.details.toPlainText())
        for term in ("rates", "letters", "sheets"):
            w.search.clear()
            QTest.keyClicks(w.search, term)
            QTest.keyClick(w.search, Qt.Key.Key_Return)
            self.ready()
        self.assertEqual(w.heading.text(), "parcel_ledger.rates.letters.quote")
        self.assertIn("sheets", w.details.toPlainText())
        QTest.keyClick(w.results, Qt.Key.Key_Up, Qt.AltModifier)
        self.ready()
        self.assertEqual(w.data["module"], "parcel_ledger.rates")
        self.assertEqual(w.search.text(), "letters")
        self.assertEqual(w.current()["name"], "parcel_ledger.rates.letters")

    def test_keyboard_results_empty_search_and_reading_details(self):
        w = self.open(build(self.project))
        QTest.keyClicks(w.search, "no_match_here")
        self.assertIn("No matches", w.search.accessibleDescription())
        self.assertIn("Escape", w.details.toPlainText())
        QTest.keyClick(w.search, Qt.Key_Escape)
        self.assertEqual(w.search.text(), "")
        QTest.keyClicks(w.search, "shipping")
        QTest.keyClick(w.search, Qt.Key_Down)
        self.assertTrue(w.results.hasFocus())
        self.assertEqual(w.current()["name"], "calculate_shipping")
        QTest.keyClick(w.results, Qt.Key_Up)
        self.assertTrue(w.search.hasFocus())
        self.assertEqual(w.search.selectedText(), "shipping")
        QTest.keyClick(w.search, Qt.Key_Down)
        QTest.keyClick(w.results, Qt.Key_Return)
        self.assertTrue(w.details.hasFocus())
        self.assertTrue(w.details.isReadOnly())
        self.assertEqual(
            w.details.accessibleDescription(), "parcel_ledger.calculate_shipping"
        )
        w.refresh.trigger()
        self.ready()
        self.assertTrue(w.details.hasFocus())
        self.assertEqual(w.current()["name"], "calculate_shipping")
        QTest.keyClick(w.details, Qt.Key_F, Qt.ControlModifier)
        self.assertTrue(w.search.hasFocus())

    def test_failed_child_can_retry_or_return_to_parent_without_stale_details(self):
        f = build(self.project)
        w = self.open(f)
        child = f.package / "dispatch.py"
        original = child.read_bytes()
        w.search.setText("dispatch")
        try:
            child.unlink()
            QTest.keyClick(w.search, Qt.Key_Return)
            self.ready(failed=True)
            self.assertEqual(w.results.count(), 0)
            self.assertFalse(w.search.isEnabled() or w.find.isEnabled())
            self.assertTrue(w.details.hasFocus() and w.parent_action.isEnabled())
            self.assertIn("Could not read", w.heading.accessibleName())
            self.assertIn("parcel_ledger.dispatch", w.details.toPlainText())
            self.assertIn("Refresh to retry", w.details.toPlainText())
            self.assertNotIn("calculate_shipping", w.details.toPlainText())
            QTest.keyClick(w.details, Qt.Key_Up, Qt.AltModifier)
            self.ready()
            self.assertEqual(w.data["module"], "parcel_ledger")
            self.assertIn("No matches", w.search.accessibleDescription())
        finally:
            child.write_bytes(original)
        w.refresh.trigger()
        self.ready()
        self.assertTrue(w.search.hasFocus())
        QTest.keyClick(w.search, Qt.Key_Return)
        self.ready()
        self.assertEqual(w.data["module"], "parcel_ledger.dispatch")

    def test_failed_refresh_clears_alias_and_retries_the_same_module(self):
        f = build(self.project)
        w = self.open(f)
        root = f.package / "__init__.py"
        original = root.read_bytes()
        try:
            root.write_bytes(original.replace(b".rates.parcel", b".rates.letters"))
            w.refresh.trigger()
            self.ready(failed=True)
            self.assertIn("changed origin", w.details.toPlainText())
            self.assertFalse(w.parent_action.isEnabled())
            self.assertTrue(w.refresh.isEnabled())
        finally:
            root.write_bytes(original)
        w.refresh.trigger()
        self.ready()
        self.assertEqual(w.current()["origin"], "parcel_ledger.rates.parcel.quote")

    def test_unbroken_qualified_names_keep_both_panes_usable(self):
        f = build(self.project)
        module = "rate_" + "x" * 86
        call = "price_" + "y" * 180
        (f.package / (module + ".py")).write_text(
            f"def {call}(count:int): return count\n"
        )
        w = self.open(f)
        w.resize(640, 480)
        w.search.setText(module)
        QTest.keyClick(w.search, Qt.Key_Return)
        self.ready()
        QTest.keyClick(w.search, Qt.Key_Down)
        QTest.keyClick(w.results, Qt.Key_Return)
        self.app.processEvents()
        target = f"parcel_ledger.{module}.{call}"
        self.assertLessEqual(w.width(), 640)
        self.assertGreater(w.results.width(), 100)
        self.assertGreater(w.details.width(), 100)
        self.assertEqual(w.heading.accessibleName(), target)
        self.assertIn(target, w.details.toPlainText())
        self.assertEqual(w.results.currentItem().text(), call)


if __name__ == "__main__":
    unittest.main()

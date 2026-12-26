"""Native library browsing, composition and reviewed one-use launches."""

import os
import sys
import sysconfig
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from hug_studio.library import LibraryForm, LibraryWindow, PageForm, SignatureReview
from hug_studio.session import Session

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_library_runtime
from test_insert_runtime import APP, AUTH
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

    def at(
        self,
        folder,
        target="parcel_ledger.calculate_shipping",
        kind="project",
        *,
        project=None,
    ):
        root = source_argument(folder)
        session = self.enterContext(
            Session(
                SCRIPTS / ("hug-studio" + SUFFIX),
                [
                    "--project",
                    source_argument(project) if project else root,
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

    def composition(self):
        self.wait(lambda: QApplication.activeModalWidget() and not self.window.pending)
        d = QApplication.activeModalWidget()
        self.assertIsInstance(d, PageForm)
        self.assertFalse(d.approve.isChecked() or d.save.isEnabled())
        self.assertFalse(self.window.runner.action.isEnabled())
        return d

    def price(self, d):
        for name, value in (("weight", "float"), ("international", "bool")):
            self.assertEqual(d.choices[name].currentIndex(), -1)
            self.press(d.review)
            self.assertIn(name, d.problem.text())
            self.assertIs(d.focusWidget(), d.choices[name])
            d.choices[name].setCurrentText(value)
        d.action.setText("estimate")
        d.binding.setText("calculator")
        d.button.setText("Calculate price")
        self.press(d.review)
        self.assertIs(d.focusWidget(), d.summary, d.problem.text())
        self.assertFalse(d.save.isEnabled())

    def reverse(self, expected):
        w = self.window
        self.assertEqual(w.undo_page.text(), expected + " page change")
        old = w.reverse
        self.press(w.undo_page)
        d = self.composition()
        self.assertIn("hug.library.bind(", d.summary.toPlainText())
        self.assertEqual(d.save.text(), "Save " + expected.lower())
        self.press(d.approve)
        self.press(d.save)
        self.assertNotEqual(w.reverse, old)

    def test_keyboard_add_review_disabled_preview_save_reverse_and_redo(self):
        f = build(self.project)
        before = snapshot(f.source)
        w = self.at(f.source)
        QTest.keyClick(w.search, Qt.Key_I, Qt.ControlModifier)
        d = self.composition()
        self.assertIs(d.focusWidget(), d.destination)
        self.assertEqual(d.destination.currentIndex(), -1)
        self.press(d.review)
        self.assertIn("destination", d.problem.text())
        QTest.keyClick(d.destination, Qt.Key_Down)
        self.assertIn("Public", d.access.text())
        QTest.keyClick(d.destination, Qt.Key_Tab)
        self.assertIs(d.focusWidget(), d.page.heading)
        QTest.keyClicks(d.page.heading, "Shipping desk")
        QTest.keyClick(d.page.heading, Qt.Key_Return)
        self.assertTrue(d.isVisible())
        self.assertIn("weight", d.problem.text())
        self.price(d)
        text = d.summary.toPlainText()
        self.assertIn("no access guard", text)
        self.assertIn("parcel_ledger.rates.parcel.quote", text)
        proposed = "".join(
            line[1:]
            for line in text.splitlines(keepends=True)
            if line.startswith("+") and not line.startswith("+++")
        ).encode()
        self.assertIn(b"from parcel_ledger import calculate_shipping\n", proposed)
        self.assertIn(
            b"estimate = hug.library.bind(calculate_shipping, weight=float, international=bool)",
            proposed,
        )
        self.assertIn(
            b'calculator = hug.form(estimate, button="Calculate price")', proposed
        )
        self.assertIn(b'hug.heading("Shipping desk")', proposed)
        d.tabs.setCurrentIndex(1)
        [submit] = [
            b
            for b in d.tabs.currentWidget().findChildren(QPushButton)
            if b.text() == "Calculate price"
        ]
        self.assertFalse(submit.isEnabled())
        self.assertEqual(snapshot(f.source), before)
        self.press(d.approve)
        QTest.keyClick(d.approve, Qt.Key_Return)
        self.assertTrue(d.isVisible())
        self.assertFalse(w.pending)
        self.press(d.back)
        self.assertEqual(d.choices["international"].currentData(), "bool")
        self.press(d.review)
        self.assertEqual(d.summary.toPlainText(), text)
        self.assertFalse(d.approve.isChecked() or d.save.isEnabled())
        self.press(d.approve)
        self.press(d.save)
        self.assertEqual(snapshot(f.source), before | {"app.py": proposed})
        self.assertIs(w.focusWidget(), w.results)
        self.reverse("Undo")
        self.assertEqual(snapshot(f.source), before)
        self.reverse("Redo")
        self.check_source(f, before | {"app.py": proposed})
        self.assertEqual(w.session.request("runstatus"), {"running": False})

    def test_local_drop_opens_only_the_selected_function_and_checks_guard(self):
        f = build(self.project)
        (f.source / "auth.py").write_bytes(AUTH)
        (f.source / "app.py").write_bytes(APP)
        before = snapshot(f.source)
        w = self.at(f.source)
        self.assertTrue(w.results.dragEnabled())

        # Qt's offscreen platform has no OS drag loop. Deliver the two real Qt
        # events in its place and require the currently dragging results list.
        class Enter(QDragEnterEvent):
            def source(self):
                return w.results

        class Drop(QDropEvent):
            def source(self):
                return w.results

        def deliver(drag, actions):
            self.assertFalse(drag.mimeData().hasText())
            for kind, accepted in (
                (QDragEnterEvent, False),
                (Enter, True),
                (Drop, True),
            ):
                event = kind(
                    QPoint(7, 7), actions, drag.mimeData(), Qt.LeftButton, Qt.NoModifier
                )
                QApplication.sendEvent(w.add_page, event)
                self.assertEqual(event.isAccepted(), accepted)
            return Qt.CopyAction

        with patch("hug_studio.library.QDrag.exec", deliver):
            w.results.startDrag(Qt.CopyAction)
        d = self.composition()
        self.assertEqual(d.destination.currentIndex(), -1)
        d.destination.setCurrentIndex(
            d.destination.findText("quotes", Qt.MatchContains)
        )
        self.assertIn("Public", d.access.text())
        d.placement.setCurrentIndex(0)
        d.destination.setCurrentIndex(
            d.destination.findText("Guarded", Qt.MatchContains)
        )
        self.assertIn("no account", d.access.text())
        self.assertEqual(d.placement.currentIndex(), -1)
        self.press(d.review)
        self.assertIn("position", d.problem.text())
        d.placement.setCurrentIndex(1)
        self.price(d)
        self.assertIn("auth.identify", d.summary.toPlainText())
        self.assertIn("no account", d.summary.toPlainText())
        self.assertEqual(snapshot(f.source), before)
        self.press(d.approve)
        self.press(d.save)
        saved = (f.source / "app.py").read_bytes()
        self.assertIn(b'@hug.page("/", provide={"_actor": identify})', saved)
        self.assertIn(b"        calculator,\n        hug.text(", saved)
        self.assertIn(b"# Keep the units beside the form.", saved)
        self.reverse("Undo")
        self.check_source(f, before)

    def test_route_or_guard_change_before_review_blocks_preview_and_approval(self):
        f = build(self.project)
        path = f.source / "app.py"
        (f.source / "auth.py").write_bytes(AUTH)
        path.write_bytes(APP)
        w = self.at(f.source)
        self.press(w.add_page)
        d = self.composition()
        d.destination.setCurrentIndex(
            d.destination.findText("Guarded", Qt.MatchContains)
        )
        d.placement.setCurrentIndex(1)
        d.choices["weight"].setCurrentText("float")
        d.choices["international"].setCurrentText("bool")
        for change in (
            APP.replace(b'"/", provide', b'"/desk", provide'),
            APP.replace(b', provide={"_actor": identify}', b"").replace(
                b"*, _actor", b""
            ),
        ):
            path.write_bytes(change)
            before = snapshot(f.source)
            self.press(d.review)
            self.assertIn("route or access changed", d.problem.text())
            self.assertIs(d.focusWidget(), d.destination)
            self.assertFalse(d.approve.isVisible() or d.save.isEnabled() or d.digest)
            self.assertFalse(d.summary.toPlainText())
            self.assertEqual(d.tabs.count(), 1)
            self.check_source(f, before)
        QTest.keyClick(d, Qt.Key_Escape)

    def test_changed_provider_blocks_save_and_keeps_the_draft(self):
        f = build(self.project)
        (f.source / "auth.py").write_bytes(AUTH)
        (f.source / "app.py").write_bytes(APP)
        w = self.at(f.source)
        self.press(w.add_page)
        d = self.composition()
        d.destination.setCurrentIndex(
            d.destination.findText("Guarded", Qt.MatchContains)
        )
        d.placement.setCurrentIndex(1)
        self.price(d)
        (f.source / "auth.py").write_bytes(AUTH + b"\n# Outside change\n")
        changed = snapshot(f.source)
        self.press(d.approve)
        self.press(d.save)
        self.assertTrue(d.problem.text())
        self.assertFalse(d.save.isEnabled() or d.approve.isEnabled() or w.reverse)
        self.press(d.back)
        self.assertEqual(d.placement.currentIndex(), 1)
        self.assertEqual(d.button.text(), "Calculate price")
        self.assertEqual(d.choices["weight"].currentData(), "float")
        QTest.keyClick(d, Qt.Key_Escape)
        self.assertTrue(w.add_page.isEnabled())
        self.check_source(f, changed)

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

    def test_library_window_icon(self):
        w = self.open(build(self.project))
        self.assertFalse(w.windowIcon().pixmap(32, 32).isNull())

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
        w.search.setText("quote")
        self.press(w.add_page)
        page = self.composition()
        self.assertEqual(page.choices["weight"].count(), 1)
        self.assertEqual(page.choices["weight"].itemText(0), "float")
        self.assertEqual(page.choices["weight"].currentIndex(), -1)
        QTest.keyClick(page, Qt.Key_Escape)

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

    def compiled(self):
        shared = sysconfig.get_config_var("DESTSHARED")
        root = Path(shared) if shared else Path(sys.base_prefix) / "DLLs"
        if not any(root.glob("math.*")):
            self.skipTest("A separate compiled math module is unavailable.")
        w = self.at(root, "math.sqrt", "stdlib", project=self.project)
        self.assertFalse(w.add_page.isEnabled() or w.results.dragEnabled())
        self.assertIn("Compiled", w.page_hint.text())
        self.assertTrue(w.inspect.isVisible())
        return w

    def signature(self, button):
        self.press(button)
        d = QApplication.activeModalWidget()
        self.assertIsInstance(d, SignatureReview)
        self.assertIs(d.focusWidget(), d.summary)
        self.assertFalse(d.approve.isChecked() or d.inspect.isEnabled())
        text = d.summary.toPlainText()
        self.assertIn("Standard library · math.sqrt", text)
        self.assertIn("network", text)
        self.assertIn("does not call", text)
        self.assertNotIn(d.approval, text)
        return d

    def test_trusted_inspection_then_separate_review_to_save_sqrt_and_undo(self):
        w = self.compiled()
        before = snapshot(self.project)
        with patch.object(w.session, "request", wraps=w.session.request) as request:
            d = self.signature(w.inspect)
            self.press(d.approve)
            QTest.keyClick(d, Qt.Key_Escape)
            self.assertIsNone(w.inspection)
            self.assertFalse(w.add_page.isEnabled())
            d = self.signature(w.inspect)
            self.press(d.approve)
            self.press(d.inspect)
            self.assertEqual(
                [call.args[0] for call in request.call_args_list],
                ["libraryinspectreview", "libraryinspectreview", "libraryinspect"],
            )
        self.assertFalse(w.inspect.isVisible())
        self.assertIs(w.focusWidget(), w.details)
        observed = w.details.toPlainText()
        self.assertIn("Observed signature", observed)
        self.assertIn("x · positional only · Required · No scalar annotation", observed)
        token = w.inspection["inspection"]
        self.assertNotIn(token, observed)
        self.assertEqual(snapshot(self.project), before)
        self.press(w.add_page)
        d = self.composition()
        d.destination.setCurrentIndex(0)
        d.page.heading.setText("Square root")
        self.assertEqual(d.choices["x"].currentIndex(), -1)
        self.press(d.review)
        self.assertIn("type for x", d.problem.text())
        d.choices["x"].setCurrentText("float")
        self.press(d.review)
        self.assertFalse(d.approve.isChecked() or d.save.isEnabled())
        text = d.summary.toPlainText()
        self.assertIn("Trusted inspection observed x", text)
        self.assertIn("+from math import sqrt", text)
        self.assertNotIn(token, text)
        self.assertEqual(snapshot(self.project), before)
        self.press(d.approve)
        self.press(d.save)
        page = (self.project / "app.py").read_text()
        self.assertIn("hug.library.bind(sqrt, x=float)", page)
        self.assertNotIn(token, page)
        self.reverse("Undo")
        self.assertEqual(snapshot(self.project), before)
        self.assertEqual(w.session.request("runstatus"), {"running": False})
        w.refresh.trigger()
        self.ready()
        self.assertIsNone(w.inspection)
        self.assertFalse(w.add_page.isEnabled())
        self.assertNotIn("Observed signature", w.details.toPlainText())

    def test_replaced_inspection_approval_cannot_retry(self):
        w = self.compiled()
        d = self.signature(w.inspect)
        w.session.request(
            "libraryinspectreview",
            module="math",
            name="sqrt",
            revision=w.data["revision"],
        )
        self.press(d.approve)
        self.press(d.inspect)
        self.assertIn("Refresh", d.problem.text())
        self.assertFalse(d.approve.isEnabled() or d.inspect.isEnabled() or d.approval)
        QTest.keyClick(d, Qt.Key_Escape)
        self.assertIsNone(w.inspection)
        self.assertTrue(w.inspect.isEnabled())
        self.assertFalse(w.add_page.isEnabled())

    def test_run_chooser_preserves_manual_input_and_requires_a_separate_launch(self):
        w = self.compiled()
        d = self.form("web")
        name, _ = d.manual[0]
        name.setText("manual")
        self.press(d.inspect)
        self.assertIs(QApplication.activeModalWidget(), d)
        self.assertIn("manual", d.problem.text())
        self.assertEqual(name.text(), "manual")
        name.clear()
        check = self.signature(d.inspect)
        self.press(check.approve)
        self.press(check.inspect)
        self.assertIs(QApplication.activeModalWidget(), d)
        self.assertFalse(d.manual or w.runner.process or d.start.isEnabled())
        self.assertIs(d.focusWidget(), d.choices["x"])
        self.assertEqual(d.choices["x"].currentIndex(), -1)
        d.choices["x"].setCurrentText("float")
        self.press(d.review)
        self.assertIn("x · float", d.summary.toPlainText())
        self.assertIn("Observed x · positional only", d.summary.toPlainText())
        self.assertFalse(d.approve.isChecked() or d.start.isEnabled())
        self.assertEqual(w.session.request("runstatus"), {"running": False})
        self.press(d.approve)
        self.press(d.start)
        self.assertTrue(w.runner.url, w.statusBar().currentMessage())
        self.assertEqual(
            test_library_runtime.Library.submit(
                self, urlsplit(w.runner.url), {"x": "25"}
            ),
            "5.0",
        )
        self.stop()
        self.assertIsNotNone(w.inspection)
        w.search.setText("missing")
        w.search.setText("sqrt")
        self.assertIsNone(w.inspection)
        self.assertFalse(w.add_page.isEnabled())

    def test_compiled_member_needs_explicit_parameter_name_and_type(self):
        w = self.compiled()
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

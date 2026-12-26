"""Installed checks for keyboard browsing before full project discovery."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from hug_studio.desktop import Studio
from hug_studio.recovery import Recovery
from hug_studio.session import Session

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop
from test_recovery_runtime import STAGE
from test_runtime import HUG, SUFFIX, protocol_args

KEY = Qt.Key
RATES = (
    qt_desktop.MARKER
    + b'''
def adjust(amount: int):
    return amount

def estimate(weight: float):
    """Price a package."""
    Path(__file__).with_name("called").touch()
    return weight * 3
'''
)


REGISTRATIONS = (
    qt_desktop.MARKER
    + b"""
import hug

@hug.ui("/estimate-ui")
@hug.cli()
@hug.get("/estimate-get")
def estimate(weight: float):
    return weight * 3

alias = estimate

def _account_provider(request):
    return "local"

@hug.post("/submit-private", provide={"_actor": _account_provider})
def submit(amount: int, *, _actor):
    return amount

@hug.page("/authoring-view")
def home():
    return hug.text("Shipping")

@hug.stream("/shipment-changes")
def changes(reference: int):
    yield str(reference)

def plain(total: int):
    return total
"""
)


class ProjectTree(unittest.TestCase):
    wait = qt_desktop.Desktop.wait

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.package = self.root / "cargo"
        self.package.mkdir()
        (self.package / "__init__.py").write_bytes(
            qt_desktop.MARKER
            + b"from .rates import estimate as quick\ndef days(n: int): return n\n"
        )
        self.source = self.package / "rates.py"
        self.source.write_bytes(RATES)
        self.archive = self.root / "archive"
        self.archive.mkdir()
        for index in range(255):
            (self.archive / f"source{index}.py").write_text("# No forms.\n")

    def tearDown(self):
        for name in ("imported", "called"):
            self.assertFalse(list(self.root.rglob(name)))

    def launch(self):
        session = self.enterContext(
            Session(
                HUG.with_name("hug-studio" + SUFFIX),
                ["--project", str(self.root), "--hug", str(HUG), *protocol_args()],
                native=True,
            )
        )
        self.api = self.enterContext(
            patch.object(session, "request", wraps=session.request)
        )
        w = self.window = Studio(session)
        self.addCleanup(qt_desktop.Desktop.retire, w)
        self.chooser = self.enterContext(patch.object(w, "choose"))
        w.show()
        self.idle()
        return w.browser

    def idle(self):
        self.wait(lambda: not self.window.pending)

    def keys(self, *keys):
        for key in keys:
            widget = self.app.focusWidget()
            self.assertIsNotNone(widget)
            if isinstance(key, str):
                QTest.keyClicks(widget, key)
            elif isinstance(key, tuple):
                QTest.keyClick(widget, *key)
            else:
                QTest.keyClick(widget, key)
            self.idle()

    def nested(self):
        root = self.root / "domestic" / "dispatch"
        root.mkdir(parents=True)
        for name in ("estimation", "estimator"):
            (root / f"{name}.py").write_bytes(RATES.replace(b"amount", b"price"))
        b = self.launch()
        self.window.resize(360, 640)
        enter = KEY.Key_Return
        self.keys("domestic", enter, enter, enter, enter, enter, KEY.Key_End, enter)
        self.assertEqual(b.path.currentData(), "domestic.dispatch.estimator")
        self.assertTrue(b.filter.hasFocus())
        return b

    def test_keyboard_back_restores_module_filter_and_up_finds_the_child(self):
        b = self.nested()
        back = (KEY.Key_Left, Qt.AltModifier)
        self.keys("price", KEY.Key_Return, KEY.Key_End, (KEY.Key_F, Qt.ControlModifier))
        self.assertEqual(b.results.currentRow(), 1)
        self.keys(KEY.Key_Tab, KEY.Key_Return, KEY.Key_End)
        self.assertTrue(b.results.hasFocus())
        self.assertEqual(b.current()["module"], "domestic.dispatch.estimator")
        before = self.api.call_count
        self.keys(back)
        self.assertEqual(self.api.call_count, before)
        self.assertEqual(b.filter.text(), "price")
        self.assertEqual(b.current()["name"], "estimate")
        self.assertTrue(b.filter.hasFocus())
        (self.root / "domestic" / "dispatch" / "billing.py").touch()
        self.keys(back)
        self.assertEqual(b.path.currentData(), "domestic.dispatch")
        self.assertEqual(b.results.currentRow(), 2)
        self.assertEqual(b.current()["name"], "domestic.dispatch.estimator")
        self.assertTrue(b.results.hasFocus())
        self.assertFalse(any(c.args[0] == "project" for c in self.api.call_args_list))

    def test_long_scan_diagnostic_preserves_identity_and_keyboard_retry(self):
        from PySide6.QtGui import QAccessible

        broken = self.archive / ("pending_" + "file" * 32 + ".py")
        broken.write_text("bad syntax !")
        b = self.nested()
        enter = KEY.Key_Return
        self.keys(enter, KEY.Key_End, enter, enter)
        self.assertEqual(self.api.call_args, call("project"))
        self.assertTrue(b.filter.hasFocus())
        self.assertEqual(b.current()["name"], "estimate")
        for width in (360, 800):
            self.window.resize(width, 640)
            self.app.processEvents()
            self.assertLessEqual(self.window.width(), width)
            node = QAccessible.queryAccessibleInterface(b.status)
            self.assertIn(broken.name, node.text(QAccessible.Text.Name))
            self.assertIn(broken.name, b.details.toPlainText())
        broken.write_text("# repaired\n")
        self.keys(enter, KEY.Key_Home, KEY.Key_End, enter, enter)
        self.assertEqual(self.window.draft.opened["name"], "estimate")
        target = self.window.targets[self.window.target]
        self.assertEqual(Path(target["file"]), Path("domestic/dispatch/estimator.py"))
        self.chooser.assert_not_called()

    def browse(self, text):
        b = self.window.browser
        b.filter.setText(text)
        QTest.keyClick(b.filter, KEY.Key_Return)
        self.assertTrue(b.results.hasFocus())
        QTest.keyClick(b.results, KEY.Key_Return)
        self.idle()

    def search(self, query):
        b = self.window.browser
        b.filter.setText(query)
        b.search.setFocus()
        QTest.keyClick(b.search, KEY.Key_Return)
        self.idle()

    def test_lazy_modules_keyboard_filter_and_exact_search_hit(self):
        b = self.launch()
        w = self.window
        self.assertFalse(w.ready)
        self.assertFalse(w.choose_action.isEnabled())
        self.assertFalse(w.runner.action.isEnabled())
        self.assertTrue(b.filter.hasFocus())
        self.assertEqual(self.api.call_args_list, [call("project_tree", module="")])
        self.browse("cargo")
        self.assertEqual(b.path.currentData(), "cargo")
        b.filter.setText("quick")
        self.assertIn("reexport", b.details.toPlainText())
        self.assertFalse(b.open.isEnabled())
        self.browse("rates")
        self.assertEqual(b.path.currentData(), "cargo.rates")
        b.filter.setText("weight package")
        self.assertEqual(b.current()["name"], "estimate")
        self.assertEqual(self.api.call_count, 3)
        QTest.keyClick(b.filter, KEY.Key_Left, Qt.AltModifier)
        self.idle()
        self.assertEqual(b.path.currentData(), "cargo")
        b.path.setCurrentIndex(0)
        self.assertFalse(b.open.isEnabled())
        self.assertIn("Choose Go", b.details.toPlainText())
        b.go.click()
        self.idle()
        self.assertEqual(b.path.currentData(), "")
        self.search("price a package")
        self.assertEqual(
            self.api.call_args, call("project_search", query="price a package")
        )
        self.assertTrue(b.results.hasFocus())
        QTest.keyClick(b.results, KEY.Key_Return)
        self.idle()
        self.assertEqual(self.api.call_args, call("project_tree", module="cargo.rates"))
        self.assertEqual(b.current()["name"], "estimate")
        self.assertEqual(b.results.currentRow(), 1)
        self.assertFalse(any(c.args[0] == "project" for c in self.api.call_args_list))
        QTest.keyClick(b.results, KEY.Key_Return)
        self.assertTrue(b.open.hasFocus())
        self.assertFalse(w.pending)
        QTest.keyClick(b.open, KEY.Key_Return)
        self.idle()
        self.assertIsNone(w.browser)
        self.assertEqual(w.draft.opened["name"], "estimate")
        self.assertEqual(Path(w.targets[w.target]["file"]), Path("cargo/rates.py"))
        self.assertEqual(
            self.api.call_args_list[-2:],
            [call("project"), call("open", target=w.target)],
        )
        self.chooser.assert_not_called()

    def test_package_definition_resolves_to_source_initializer(self):
        b = self.launch()
        self.browse("cargo")
        b.filter.setText("days")
        self.assertEqual(b.current()["name"], "days")
        b.open.click()
        self.idle()
        w = self.window
        self.assertEqual(w.draft.opened["name"], "days")
        self.assertEqual(Path(w.targets[w.target]["file"]), Path("cargo/__init__.py"))

    def test_exported_alias_hit_displays_its_origin_without_enabling_edits(self):
        self.source.write_bytes(RATES + b"\nquote = estimate\n")
        b = self.launch()
        self.search("cargo.rates.quote")
        self.assertEqual(b.current()["name"], "quote")
        QTest.keyClick(b.results, KEY.Key_Return)
        self.idle()
        self.assertEqual(b.current()["name"], "quote")
        self.assertIn("cargo.rates.estimate", b.details.toPlainText())
        self.assertIn("alias", b.details.toPlainText())
        self.assertFalse(b.open.isEnabled())
        self.assertFalse(self.window.ready)

    def test_stale_search_hit_is_not_replaced_by_the_first_function(self):
        b = self.launch()
        self.search("estimate")
        self.source.write_bytes(RATES.replace(b"estimate", b"renamed"))
        b.open.click()
        self.idle()
        self.assertEqual(b.path.currentData(), "cargo.rates")
        self.assertIn("changed", b.status.text())
        self.assertIsNone(b.current())
        self.assertFalse(b.open.isEnabled())
        self.assertEqual(self.api.call_count, 3)
        self.assertFalse(self.window.ready)

    def test_renamed_between_module_and_full_scan_shows_current_targets(self):
        b = self.launch()
        self.browse("cargo")
        self.browse("rates")
        b.filter.setText("estimate")
        self.source.write_bytes(RATES.replace(b"estimate", b"renamed"))
        b.open.click()
        self.idle()
        self.chooser.assert_called_once()
        self.assertIsNone(self.window.draft)
        self.assertIsNone(self.window.browser)
        self.assertIn("renamed", [t["name"] for t in self.window.targets])
        self.assertEqual(self.api.call_args, call("project"))

    def test_broken_sibling_and_search_failure_leave_browsing_available(self):
        broken = self.archive / "source0.py"
        broken.write_text("invalid python !")
        b = self.launch()
        self.search("estimate")
        self.assertIn("skipped", b.status.text())
        b.up.click()
        self.search("x" * 129)
        self.assertIn("128", b.status.text())
        self.assertEqual(self.api.call_count, 3)
        b.project.click()
        self.idle()
        self.assertIn("hug design FILE.py", b.status.text())
        self.assertIs(self.window.browser, b)
        self.browse("cargo")
        self.assertEqual(b.path.currentData(), "cargo")
        broken.write_text("# repaired\n")
        b.project.click()
        self.idle()
        self.assertIsNone(self.window.browser)
        self.assertTrue(self.window.ready)
        self.assertIsNotNone(self.window.overview)

    def test_recovery_precedes_browsing(self):
        (self.root / STAGE).write_text("pending")
        self.assertIsNone(self.launch())
        self.assertEqual(
            self.api.call_args_list, [call("project_tree", module=""), call("project")]
        )
        dialog = self.app.activeModalWidget()
        self.assertIsInstance(dialog, Recovery)
        self.assertFalse(self.window.ready)
        dialog.reject()

    def test_recovery_displaces_browsing_after_startup(self):
        b = self.launch()
        (self.root / STAGE).write_text("pending")
        b.go.click()
        self.idle()
        dialog = self.app.activeModalWidget()
        self.assertIsInstance(dialog, Recovery)
        self.assertFalse(self.window.ready)
        self.assertIsNone(self.window.browser)
        dialog.reject()

    def test_small_project_uses_regular_startup(self):
        (self.archive / "source0.py").unlink()
        self.assertIsNone(self.launch())
        self.assertEqual(
            self.api.call_args_list[:2],
            [call("project_tree", module=""), call("project")],
        )
        self.assertIsNotNone(self.window.overview)

    def test_same_name_child_and_function_cannot_choose_on_behalf_of_the_user(self):
        (self.package / "days.py").write_text("def test(n: int): return n\n")
        b = self.launch()
        self.browse("cargo")
        b.filter.setText("days(")
        self.assertEqual(b.current()["origin"], "cargo.days")
        self.assertFalse(b.open.isEnabled())
        self.assertFalse(self.window.ready)

    def test_enter_shows_read_only_guidance_above_long_documentation(self):
        self.source.write_bytes(
            REGISTRATIONS.replace(
                b"    return weight * 3",
                b'    """'
                + b"Detailed guidance. " * 30
                + b'"""\n    return weight * 3',
            )
        )
        b = self.launch()
        self.window.resize(320, 690)
        self.browse("cargo")
        self.browse("rates")
        self.wait(lambda: b.width() <= 320)
        before = self.api.call_count
        for name, key, notice in (
            ("estimate", KEY.Key_Return, "Direct registrations"),
            ("alias", KEY.Key_Enter, "Read-only alias"),
        ):
            with self.subTest(name=name):
                b.filter.setFocus()
                b.filter.setText(name)
                self.keys(KEY.Key_Return)
                self.assertTrue(b.results.hasFocus())
                self.assertEqual(b.current()["name"], name)
                self.assertFalse(b.open.isEnabled())
                self.keys(key)
                self.assertTrue(b.details.hasFocus())
                self.assertIn(notice, b.details.toPlainText())
                guidance = b.details.document().find("Edit project")
                self.assertFalse(guidance.isNull())
                self.assertTrue(
                    b.details.viewport().rect().contains(b.details.cursorRect(guidance))
                )
                self.keys(KEY.Key_Backtab)
                self.assertTrue(b.results.hasFocus())
                self.assertEqual(b.current()["name"], name)
        self.assertEqual(self.api.call_count, before)
        self.assertFalse(self.window.ready)
        self.chooser.assert_not_called()

    def test_direct_registration_filters_and_read_only_search_hit(self):
        self.source.write_bytes(REGISTRATIONS)
        b = self.launch()
        self.window.resize(360, 640)
        self.browse("cargo")
        self.assertFalse(b.registration.isVisible())
        self.browse("rates")
        self.assertLessEqual(self.window.width(), 360)
        self.assertNotIn("submit-private", str(b.data))
        self.assertNotIn("_account_provider", str(b.data))
        self.assertEqual(b.current()["evidence"], "alias")
        self.assertEqual(b.current()["authored_surfaces"], [])
        self.assertNotIn("Direct registrations", b.details.toPlainText())
        self.assertFalse(b.open.isEnabled())
        self.assertEqual(b.registration.currentText(), "All entries")
        before = self.api.call_count
        self.keys(KEY.Key_Tab, KEY.Key_Down)
        self.assertTrue(b.registration.hasFocus())
        self.assertEqual(b.registration.currentText(), "Direct registrations")
        self.assertEqual(
            [c["name"] for c in b.rows], ["changes", "estimate", "home", "submit"]
        )
        for surface, name in (
            ("CLI", "estimate"),
            ("GET", "estimate"),
            ("PAGE", "home"),
            ("POST", "submit"),
            ("STREAM", "changes"),
            ("UI", "estimate"),
        ):
            self.keys(KEY.Key_Down)
            self.assertEqual(b.registration.currentText(), surface)
            self.assertEqual([c["name"] for c in b.rows], [name])
            self.assertIn(surface, b.results.item(0).text())
            self.assertIn("Read-only", b.details.toPlainText())
            self.assertIn(surface, b.details.toPlainText())
            self.assertFalse(b.open.isEnabled())
            b.activate()
        self.assertEqual(self.api.call_count, before)
        self.keys(
            (KEY.Key_F, Qt.ControlModifier), "weight", KEY.Key_Tab, KEY.Key_Return
        )
        self.assertFalse(b.registration.isVisible())
        self.keys((KEY.Key_Left, Qt.AltModifier))
        self.assertEqual(b.registration.currentText(), "UI")
        self.assertEqual(b.current()["name"], "estimate")
        self.search("cargo.rates.estimate")
        self.keys(KEY.Key_Return)
        self.assertEqual(b.current()["name"], "estimate")
        self.assertEqual(b.registration.currentText(), "All entries")
        self.assertIn("UI, CLI, GET", b.details.toPlainText())
        self.assertFalse(b.open.isEnabled())
        self.keys(KEY.Key_Return)
        self.assertFalse(any(c.args[0] == "project" for c in self.api.call_args_list))
        self.assertTrue(b.project.isEnabled())
        self.assertFalse(self.window.ready)

    def test_missing_registration_metadata_and_indirect_origins(self):
        b = self.launch()
        self.browse("cargo")
        # A prior catalog may omit this field. An indirect registration, even
        # if reported, does not register a function on this module.
        rows = [dict(item) for item in b.data["callables"]]
        for row in rows:
            if row["evidence"] == "source":
                row.pop("authored_surfaces", None)
            else:
                row["authored_surfaces"] = ["cli"]
        b.show_module(dict(b.data, callables=rows))
        self.assertFalse(b.registration.isVisible())
        b.filter.setText("quick")
        self.assertIn("reexport", b.details.toPlainText())
        self.assertIn("Read-only re-export", b.details.toPlainText())
        self.assertNotIn("CLI", b.details.toPlainText())
        self.assertFalse(b.open.isEnabled())
        b.filter.setText("days")
        self.assertTrue(b.open.isEnabled())

    def test_ambiguous_module_cannot_trigger_discovery(self):
        (self.root / "conflict.py").touch()
        (self.root / "conflict").mkdir()
        (self.root / "conflict" / "__init__.py").touch()
        b = self.launch()
        self.browse("conflict")
        self.assertTrue(b.details.hasFocus())
        self.assertFalse(b.open.isEnabled())
        self.assertIn("Edit project", b.details.toPlainText())
        self.assertTrue(b.project.isEnabled())
        self.assertEqual(self.api.call_args_list, [call("project_tree", module="")])

    def test_narrow_keyboard_breadcrumbs_and_search_limits(self):
        from PySide6.QtGui import QAccessible

        for i in range(101):
            (self.archive / f"source{i}.py").write_text(
                "def cost(units: int): return units\n"
            )
        b = self.launch()
        self.window.resize(360, 640)
        self.wait(lambda: b.width() <= 360)
        self.assertLess(b.results.y(), b.details.y())
        self.browse("cargo")
        self.browse("rates")
        QTest.keyClick(b.filter, KEY.Key_Home, Qt.AltModifier)
        self.idle()
        self.assertEqual(b.path.currentData(), "")
        self.search("cost")
        self.assertIn("limited", b.status.text())
        self.assertEqual(len(b.rows), 100)
        self.assertTrue(b.results.hasFocus())
        QTest.keyClick(b.results, KEY.Key_End)
        self.assertEqual(b.results.currentRow(), 99)
        for widget in (b.results, b.details, b.path, b.filter):
            node = QAccessible.queryAccessibleInterface(widget)
            self.assertTrue(node.text(QAccessible.Text.Name))
        QTest.keyClick(b.results, KEY.Key_Left, Qt.AltModifier)
        self.assertIsNone(b.matches)
        self.assertTrue(b.filter.hasFocus())
        self.assertFalse(any(c.args[0] == "project" for c in self.api.call_args_list))


if __name__ == "__main__":
    unittest.main()

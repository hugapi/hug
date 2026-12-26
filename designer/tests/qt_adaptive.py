"""Exercise the installed, import-free native project overview."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

from hug_studio.desktop import Studio
from hug_studio.overview import origins
from hug_studio.session import Session

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop
from test_runtime import HUG, SUFFIX, protocol_args, source_argument

SHIPPING = (
    qt_desktop.MARKER
    + b'''
def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    Path(__file__).with_name("called").touch()
    return weight * (4.50 if international else 1.25)
'''
)
DELIVERY = b'''
def estimate_delivery(weight: float, overnight: bool = False):
    """Estimate delivery time in days."""
    Path(__file__).with_name("called").touch()
    return 1 if overnight else 4
'''
KEY = Qt.Key


class Adaptive(unittest.TestCase):
    wait = qt_desktop.Desktop.wait
    type_text = qt_desktop.Desktop.type_text
    review = qt_desktop.Desktop.review

    @classmethod
    def setUpClass(cls):
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.root / "app.py"
        self.source.write_bytes(SHIPPING + DELIVERY)

    def tearDown(self):
        for name in ("imported", "called"):
            self.assertFalse((self.root / name).exists())

    def launch(self, *scope, picker=False):
        args = list(scope) or ["--project", str(self.root)]
        session = self.enterContext(
            Session(
                HUG.with_name("hug-studio" + SUFFIX),
                [*args, "--hug", str(HUG), *protocol_args()],
                native=True,
            )
        )
        w = self.window = Studio(session)
        self.addCleanup(qt_desktop.Desktop.retire, w)
        # A modal chooser at startup must fail the assertion rather than hang the test.
        with patch.object(w, "choose") as choose:
            w.show()
            self.wait(lambda: w.ready and not w.pending)
            if picker:
                choose.assert_called_once_with()
            else:
                choose.assert_not_called()
        self.assertIsNone(self.app.activeModalWidget())
        return w

    def test_project_grid_keyboard_save_return_and_click_other_field(self):
        w = self.launch()
        overview = w.overview
        self.assertIs(w.stack.currentWidget(), overview)
        self.assertIsNone(w.draft)
        self.assertFalse(w.runner.action.isEnabled())
        first, second = overview.cards
        self.assertLess(first.geometry().right(), second.x())
        for card in (first, second):
            self.assertFalse(card.view.isEnabled())
            self.assertFalse(card.view.findChild(QPushButton, "submit").isEnabled())
            self.assertTrue(card.view.findChild(QLineEdit, "weight").isVisible())
        self.assertTrue(first.edit.hasFocus())
        QTest.keyClick(first.edit, KEY.Key_Tab)
        self.wait(lambda: first.handles["weight"].hasFocus())
        QTest.keyClick(self.app.focusWidget(), KEY.Key_Return)
        self.wait(lambda: w.draft and not w.pending)
        self.assertEqual((w.target, w.selection), (first.target, "weight"))
        self.wait(lambda: self.app.focusWidget() is not None)
        self.assertEqual(self.app.focusWidget().objectName(), "prop-label")
        self.type_text("label", "Parcel mass")
        self.assertFalse(w.overview_action.isEnabled())
        QTest.keyClick(w, KEY.Key_Home, Qt.AltModifier)
        self.assertIs(w.stack.currentWidget(), w.workspace)
        self.assertTrue(w.draft.dirty)
        self.review("Parcel mass", accept=False)
        self.assertEqual(list(self.root.iterdir()), [self.source])
        self.review("Parcel mass")
        self.assertEqual(self.source.read_bytes(), SHIPPING + DELIVERY)
        self.assertIn("Parcel mass", self.source.with_suffix(".hug.toml").read_text())
        w.activateWindow()  # Offscreen Qt may leave no active window after review.
        self.wait(lambda: w.isActiveWindow() and w.overview_action.isEnabled())
        QTest.keyClick(w, KEY.Key_Home, Qt.AltModifier)
        self.wait(lambda: not w.pending and w.overview is not overview)
        first, second = w.overview.cards
        self.wait(lambda: second.isVisible())
        self.wait(lambda: first.handles["weight"].hasFocus())
        self.assertIn("Parcel mass", first.handles["weight"].accessibleName())
        self.assertIn("Weight", second.handles["weight"].accessibleName())
        handle = second.handles["overnight"]
        self.assertIs(second.childAt(handle.geometry().center()), handle)
        QTest.mouseClick(handle, Qt.LeftButton)
        self.wait(lambda: w.draft and not w.pending)
        self.assertEqual((w.target, w.selection), (second.target, "overnight"))
        self.wait(lambda: self.app.focusWidget() is not None)
        self.assertEqual(self.app.focusWidget().objectName(), "prop-label")

    def test_file_grid_reflows_and_opens_the_second_form_at_narrow_width(self):
        w = self.launch("--source", source_argument(self.source))
        first, second = w.overview.cards
        self.wait(lambda: second.isVisible())
        self.assertIn("Grid. These tools have short forms.", w.overview.origin.text())
        second.edit.setFocus()
        for width in (510, 1180, 510):
            w.resize(width, 650)
            self.wait(
                lambda width=width: w.overview.columns == (1 if width == 510 else 2)
            )
            self.assertEqual(w.overview.horizontalScrollBar().maximum(), 0)
            self.assertEqual(second.y() > first.y(), width == 510)
            self.assertTrue(second.edit.hasFocus())
        QTest.keyClick(second.edit, KEY.Key_Space)
        self.wait(lambda: w.draft and not w.pending)
        self.assertEqual(
            (w.draft.opened["name"], w.selection), ("estimate_delivery", "@form")
        )
        self.wait(lambda: self.app.focusWidget() is not None)
        self.assertTrue(self.app.focusWidget().isVisible())
        self.assertEqual(self.app.focusWidget().objectName(), "prop-title")
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_layout_explanation_requires_project_evidence(self):
        legacy = {"layout": "grid", "origins": {"layout": None, "order": []}}
        self.assertEqual(
            origins(legacy).split("    ·    "), ["Automatic layout", "Discovery order"]
        )
        self.source.write_bytes(
            SHIPPING
            + DELIVERY.replace(
                b"Estimate delivery time in days.", b"Detailed guidance. " * 30
            )
        )
        w = self.launch()
        reason = "Stack. A longer form or description needs more room."
        self.assertEqual(w.overview.plan["layout"], "stack")
        self.assertIn(reason, w.overview.origin.accessibleName())
        self.assertNotIn("Detailed guidance", w.overview.origin.text())

    def test_long_form_stack_and_excluded_placeholder(self):
        self.source.write_bytes(
            SHIPPING
            + DELIVERY.replace(
                b"weight: float", b"weight: float, length: int, width: int, height: int"
            )
            + b"\ndef unfinished(a: int):\n    raise NotImplementedError\n"
        )
        w = self.launch()
        first, second = w.overview.cards
        self.wait(lambda: second.isVisible())
        self.assertGreater(second.y(), first.y())
        self.assertEqual(len(w.targets), 3)
        self.assertTrue(w.choose_action.isEnabled())
        self.assertTrue(
            any(
                "Other project items (1)" in label.text()
                for label in w.overview.findChildren(QLabel)
            )
        )

    def test_named_open_does_not_change_scope(self):
        w = self.launch(
            "--source", source_argument(self.source), "--function", "calculate_shipping"
        )
        self.assertIsNone(w.overview)
        self.assertFalse(w.overview_action.isVisible())
        self.assertEqual(w.draft.opened["name"], "calculate_shipping")

    def test_authored_page_keeps_the_picker(self):
        with self.source.open("ab") as f:
            f.write(
                b'\nimport hug\n@hug.page("/")\ndef home():\n    return hug.heading("Shipping")\n'
            )
        w = self.launch(picker=True)
        self.assertIsNone(w.overview)

    def test_changed_source_does_not_reuse_the_field_pointer(self):
        w = self.launch()
        self.source.write_bytes((SHIPPING + DELIVERY).replace(b"weight", b"mass"))
        w.overview.cards[0].handles["weight"].click()
        self.wait(lambda: w.draft and not w.pending)
        self.assertIn("form changed", w.statusBar().currentMessage())
        self.assertEqual(w.selection, "@form")
        self.assertIn("mass", w.rows)

    def test_nested_search_and_lazy_selection_resolve_duplicate_names(self):
        for folder in ("orders", "catalog", "tools"):
            parent = self.root / folder / "tax"
            parent.mkdir(parents=True)
            (parent / "prices.py").write_bytes(
                qt_desktop.MARKER
                + b'def sum(x: int, y: int):\n    """Local rates."""\n    return x+y\n'
            )
        with patch.object(
            Session, "request", autospec=True, side_effect=Session.request
        ) as api:
            w = self.launch()
            overview = w.overview
            nav = overview.nav
            self.assertEqual(len(overview.cards), 1)
            self.assertEqual(
                sum(call.args[1] == "open" for call in api.call_args_list), 1
            )
            self.assertTrue(nav.search.hasFocus())
            nav.search.setText("unknown")
            self.assertIn("No matches", overview.notice.text())
            self.assertFalse(overview.cards)
            nav.search.setText("orders/tax sum rates x:")
            self.wait(lambda: overview.cards and not w.pending)
            item = nav.tree.currentItem()
            self.assertEqual(item.text(0), "sum")
            self.assertEqual(item.parent().text(0), "prices.py")
            self.assertEqual(overview.notice.text(), "orders › tax › prices.py › sum")
            target = overview.cards[0].target
            self.assertEqual(
                Path(w.targets[target]["file"]), Path("orders/tax/prices.py")
            )
            QTest.keyClick(nav.search, KEY.Key_Return)
            self.assertTrue(nav.tree.hasFocus())
            QTest.keyClick(nav.tree, KEY.Key_Left)
            self.assertIs(nav.tree.currentItem(), item.parent())
            QTest.keyClick(nav.tree, KEY.Key_Return)
            self.assertFalse(item.parent().isExpanded())
            QTest.keyClick(nav.tree, KEY.Key_Right)
            QTest.keyClick(nav.tree, KEY.Key_Right)
            self.wait(lambda: overview.cards and not w.pending)
            QTest.keyClick(nav.tree, KEY.Key_Return)
            self.wait(lambda: w.draft and not w.pending)
            self.assertEqual(w.target, target)
            self.assertEqual(w.selection, "@form")
        self.assertFalse(list(self.root.rglob("imported")))

    def change_layout(self, layout):
        w = self.window
        w.overview.settings.click()
        dialog = self.app.activeModalWidget()
        self.assertIsNotNone(dialog)
        dialog.layout_choice.setCurrentText(layout)
        moved = dialog.listing.item(1).text()
        dialog.down.click()
        dialog.propose.click()
        self.wait(lambda: dialog.ack.isEnabled())
        self.assertIn("hug.layout.toml", dialog.diff.toPlainText())
        self.assertEqual(dialog.summary.toPlainText().splitlines()[1], moved)
        self.assertFalse(dialog.save.isEnabled())
        return dialog

    def approve(self, d):
        w = self.window
        old = w.overview
        self.wait(lambda: d.ack.isEnabled())
        self.assertFalse(d.ack.isChecked())
        d.ack.click()
        self.assertTrue(d.save.isEnabled())
        d.save.click()
        self.wait(lambda: w.overview is not old and not w.pending)
        self.assertIsNone(self.app.activeModalWidget())

    def test_project_layout_review_history_and_reset(self):
        w = self.launch()
        settings = self.root / "hug.layout.toml"
        dialog = self.change_layout("Sidebar")
        self.assertIn(
            "Set by hug.layout.toml to sidebar.", dialog.summary.toPlainText()
        )
        self.assertIn("Grid. These tools have short forms.", w.overview.origin.text())
        self.assertFalse(settings.exists())
        dialog.reject()
        self.assertFalse(settings.exists())
        self.approve(self.change_layout("Sidebar"))
        self.assertIsNotNone(w.overview.nav)
        self.assertEqual(w.overview.cards[0].target, 1)
        saved = settings.read_bytes()
        self.assertIn(b'layout = "sidebar"', saved)
        self.assertIn(
            b'order = ["app.py:estimate_delivery","app.py:calculate_shipping"]', saved
        )
        for verb in ("Undo", "Redo"):
            self.assertEqual(w.overview.history.text(), verb + " layout")
            w.overview.history.click()
            d = self.app.activeModalWidget()
            self.wait(lambda d=d: d.ack.isEnabled())
            self.assertIn("hug.layout.toml", d.diff.toPlainText())
            self.approve(d)
            self.assertEqual(settings.exists(), verb == "Redo")
        self.assertEqual(settings.read_bytes(), saved)
        w.overview.settings.click()
        d = self.app.activeModalWidget()
        d.reset()
        d.propose.click()
        self.approve(d)
        self.assertEqual(w.overview.columns, 2)
        self.assertEqual([c.target for c in w.overview.cards], [0, 1])
        self.assertEqual(self.source.read_bytes(), SHIPPING + DELIVERY)

    def test_stale_layout_does_not_replace_external_settings(self):
        self.launch()
        d = self.change_layout("Stack")
        external = self.root / "hug.layout.toml"
        external.write_bytes(b"# My edits\n")
        d.ack.click()
        d.save.click()
        self.wait(lambda: not d.busy)
        self.assertFalse(d.save.isEnabled())
        self.assertTrue(d.status.text())
        self.assertIs(self.app.activeModalWidget(), d)
        self.assertEqual(external.read_bytes(), b"# My edits\n")
        d.reject()

    def test_explicit_grid_pages_and_read_only_file_scope(self):
        for i in range(5):
            with self.source.open("ab") as f:
                f.write(f"\ndef item_{i}(x:int): return x\n".encode())
        settings = self.root / "hug.layout.toml"
        settings.write_bytes(b'[project]\nlayout = "grid"\n')
        w = self.launch("--source", source_argument(self.source))
        overview = w.overview
        self.assertFalse(hasattr(overview, "settings"))
        self.assertEqual(len(overview.cards), 4)
        overview.next.click()
        self.wait(lambda: not w.pending)
        self.assertEqual([c.target for c in overview.cards], [4, 5, 6])
        self.assertFalse(overview.next.isEnabled())
        self.assertTrue(overview.previous.isEnabled())

    def test_enter_while_sidebar_preview_pending_opens_selected_form(self):
        (self.root / "hug.layout.toml").write_text('[project]\nlayout = "sidebar"\n')
        w = self.launch()
        nav = w.overview.nav
        waiting = []
        with patch.object(
            w, "request", side_effect=lambda op, payload, reply: waiting.append(reply)
        ):
            nav.search.setText("overnight")
        self.assertEqual(len(waiting), 1)
        QTest.keyClick(nav.search, KEY.Key_Return)
        QTest.keyClick(nav.tree, KEY.Key_Return)
        self.assertTrue(w.pending)
        self.wait(lambda: w.draft and not w.pending)
        self.assertEqual(w.draft.opened["name"], "estimate_delivery")
        self.assertEqual(w.selection, "@form")
        waiting[0](None, "The old preview failed.")
        self.assertIs(w.stack.currentWidget(), w.workspace)
        self.assertFalse(w.overview.cards)
        self.assertFalse(w.draft.dirty)

    def nested(self):
        cost = self.root / "tools" / "cost"
        cost.mkdir(parents=True)
        (cost / "prices.py").write_bytes(self.source.read_bytes())
        (cost / "days.py").write_bytes(
            qt_desktop.MARKER + b"def days(count: int): return count\n"
        )
        settings = self.root / "hug.layout.toml"
        settings.write_bytes(
            b'# Keep this comment\n[project]\nlayout = "stack"\n'
            b'order = ["tools/cost/prices.py:estimate_delivery"]\n'
        )
        return settings

    def navigate(self, scope):
        w = self.window
        before = w.overview
        w.activateWindow()
        self.wait(w.isActiveWindow)
        groups = before.groups
        groups.setFocus()
        index = groups.findData(scope)
        self.assertGreaterEqual(index, 0)
        QTest.keyClick(groups, KEY.Key_Home)
        for _ in range(index):
            QTest.keyClick(groups, KEY.Key_Down)
        self.assertEqual(groups.currentData(), scope)
        QTest.keyClick(groups, KEY.Key_Tab)
        self.assertTrue(before.browse.hasFocus())
        QTest.keyClick(before.browse, KEY.Key_Return)
        self.wait(lambda: w.overview is not before and not w.pending)
        self.assertEqual(w.overview.scope, scope)
        self.assertEqual(w.overview.groups.currentData(), scope)
        return w.overview

    def test_package_module_override_and_reset_preserve_parent_and_ancestry(self):
        settings = self.nested()
        original = settings.read_bytes()
        w = self.launch()
        package = self.navigate("tools/cost")
        self.assertEqual(len(package.cards), 3)
        self.assertIn("Set by hug.layout.toml to stack.", package.origin.text())
        self.assertIn("Layout from project", package.origin.text())
        self.assertIn("Order from project", package.origin.text())
        self.assertEqual(package.plan["preference"], "inherit")
        d = self.change_layout("Grid")
        self.assertIn("tools/cost", d.diff.toPlainText())
        self.assertEqual(settings.read_bytes(), original)
        self.approve(d)
        self.assertEqual(w.overview.scope, "tools/cost")
        self.assertEqual(w.overview.columns, 2)
        package_saved = settings.read_bytes()
        self.assertTrue(package_saved.startswith(original))
        module = self.navigate("tools/cost/prices.py")
        self.assertIn("Set by hug.layout.toml to grid.", module.origin.text())
        self.assertIn("Layout from tools/cost", module.origin.text())
        self.assertEqual(module.plan["origins"]["order"], ["project", "tools/cost"])
        self.assertEqual(len(module.cards), 2)
        inherited = [card.target for card in module.cards]
        self.assertEqual(
            [w.targets[t]["name"] for t in inherited],
            ["estimate_delivery", "calculate_shipping"],
        )
        d = self.change_layout("Automatic")
        self.assertIn("tools/cost/prices.py", d.diff.toPlainText())
        self.approve(d)
        self.assertEqual(w.overview.scope, "tools/cost/prices.py")
        self.assertEqual(w.overview.plan["preference"], "auto")
        self.assertEqual(w.overview.plan["origins"]["layout"], w.overview.scope)
        self.assertEqual([c.target for c in w.overview.cards], inherited[::-1])
        self.assertTrue(settings.read_bytes().startswith(package_saved))
        w.overview.settings.click()
        dialog = self.app.activeModalWidget()
        dialog.reset()
        self.assertEqual(dialog.layout_choice.currentData(), "inherit")
        dialog.propose.click()
        self.approve(dialog)
        self.assertEqual(w.overview.scope, "tools/cost/prices.py")
        self.assertEqual(w.overview.plan["preference"], "inherit")
        self.assertEqual(w.overview.plan["origins"]["layout"], "tools/cost")
        self.assertEqual([c.target for c in w.overview.cards], inherited)
        self.assertTrue(settings.read_bytes().startswith(package_saved))
        w.overview.history.click()
        self.approve(self.app.activeModalWidget())
        self.assertEqual(w.overview.plan["preference"], "auto")
        self.assertEqual(w.overview.scope, "tools/cost/prices.py")
        self.assertFalse(list(self.root.rglob("imported")))

    def test_single_entry_group_opens_form_and_keyboard_returns_to_project(self):
        settings = self.nested()
        original = settings.read_bytes()
        w = self.launch()
        module = self.navigate("tools/cost/days.py")
        self.assertFalse(hasattr(module, "settings"))
        self.assertEqual(len(module.cards), 1)
        QTest.keyClick(module.cards[0].edit, KEY.Key_Return)
        self.wait(lambda: w.draft and not w.pending)
        self.assertEqual(w.draft.opened["name"], "days")
        for destination in ("tools/cost/days.py", "project"):
            old = w.overview
            QTest.keyClick(w, KEY.Key_Home, Qt.AltModifier)
            self.wait(lambda old=old: w.overview is not old and not w.pending)
            self.assertEqual(w.overview.scope, destination)
        self.assertEqual(settings.read_bytes(), original)

    def test_module_launch_is_scoped_and_returns_without_project_discovery(self):
        self.nested()
        w = self.launch("--source", source_argument(self.source))
        self.assertEqual(w.overview.scope, "app.py")
        self.assertFalse(hasattr(w.overview, "groups"))
        self.assertFalse(hasattr(w.overview, "settings"))
        self.assertEqual(len(w.targets), 2)
        w.overview.cards[0].edit.click()
        self.wait(lambda: w.draft and not w.pending)
        w.overview_action.trigger()
        self.wait(lambda: w.draft is None and not w.pending)
        self.assertEqual(w.overview.scope, "app.py")
        self.assertEqual(len(w.targets), 2)

    def module_review(self, surface, expected=None):
        from PySide6.QtWidgets import QDialogButtonBox, QPlainTextEdit

        w = self.window
        item = w.overview.web_run if surface == "web" else w.overview.desktop_run
        self.assertFalse(w.runner.action.isEnabled())
        self.assertFalse(w.runner.web_action.isEnabled())
        item.setFocus()
        QTest.keyClick(item, KEY.Key_Space)
        self.wait(lambda: self.app.activeModalWidget() is not None or not w.runner.busy)
        d = self.app.activeModalWidget()
        self.assertIsNotNone(d, w.statusBar().currentMessage())
        labels = "\n".join(label.text() for label in d.findChildren(QLabel))
        self.assertIn(w.overview.run_scope, labels)
        self.assertIn("Package initializers", labels)
        self.assertIn("Discovery does not verify access", labels)
        self.assertIn("contact services", labels)
        if surface == "web":
            self.assertIn("127.0.0.1", labels)
            self.assertIn("All listed functions", labels)
        functions = d.findChild(QPlainTextEdit)
        self.assertTrue(functions.isReadOnly())
        self.assertEqual(
            functions.toPlainText().splitlines(),
            expected
            if expected is not None
            else ["calculate_shipping", "estimate_delivery"],
        )
        start = d.buttons.button(QDialogButtonBox.StandardButton.Save)
        self.assertFalse(start.isEnabled())
        self.assertFalse(d.approve.isChecked())
        self.wait(d.approve.hasFocus)
        QTest.keyClick(d.approve, KEY.Key_Space)
        self.assertTrue(start.isEnabled())
        return d, start

    def test_module_review_cancel_and_stale_approval_do_not_execute(self):
        w = self.launch()
        self.assertEqual(w.overview.run_scope, "app.py")
        dialog, _ = self.module_review("native")
        QTest.keyClick(dialog, KEY.Key_Escape)
        self.wait(lambda: not w.runner.busy)
        self.assertIsNone(w.runner.process)
        _, start = self.module_review("web")
        self.source.write_bytes(self.source.read_bytes() + b"# new revision\n")
        start.click()
        self.wait(lambda: not w.pending and not w.runner.busy)
        self.assertIsNone(w.runner.process)
        self.assertTrue(w.runner.failure)
        self.assertTrue(w.runner.link.isHidden())

    def test_reject_changed_review_identity_or_function_list(self):
        w = self.launch()
        data = {
            "name": "app",
            "kind": "web",
            "file": "app.py",
            "functions": ["calculate_shipping", "estimate_delivery"],
        }
        for replacement in (
            {"kind": "native"},
            {"file": "other.py"},
            {"functions": ["calculate_shipping"]},
            {"functions": ["calculate_shipping", "other"]},
        ):
            with (
                self.subTest(replacement=replacement),
                patch.object(w, "request") as api,
            ):
                w.overview.web_run.click()
                op, payload, review = api.call_args.args
                self.assertEqual(
                    (op, payload),
                    ("adaptive_run_review", {"scope": "app.py", "surface": "web"}),
                )
                review(data | replacement, None)
                self.assertFalse(w.runner.busy)
                self.assertIsNone(self.app.activeModalWidget())
                self.assertEqual(api.call_count, 1)

    def test_trusted_nested_module_runs_both_surfaces_and_stops(self):
        from urllib.request import urlopen

        from PySide6.QtWidgets import QMessageBox

        service = self.root / "service"
        service.mkdir()
        (service / "__init__.py").write_bytes(
            qt_desktop.MARKER.replace(b"imported", b"initialized")
        )
        (service / "quotes.py").write_bytes(SHIPPING + DELIVERY)
        w = self.launch()
        self.assertIsNone(w.overview.run_scope)
        with patch("hug_studio.desktop.QDesktopServices") as browser:
            view = self.navigate("service/quotes.py")
            self.assertEqual(view.run_scope, "service/quotes.py")
            for surface in ("native", "web"):
                with self.subTest(surface=surface):
                    dialog, start = self.module_review(surface)
                    labels = " ".join(
                        label.text() for label in dialog.findChildren(QLabel)
                    )
                    self.assertIn("service.quotes", labels)
                    self.assertFalse((service / "initialized").exists())
                    self.assertFalse((service / "imported").exists())
                    QTest.keyClick(start, KEY.Key_Space)
                    self.wait(lambda: not w.runner.busy and not w.pending)
                    self.assertTrue(w.runner.process, w.statusBar().currentMessage())
                    self.wait(lambda: (service / "imported").exists())
                    self.assertTrue((service / "initialized").exists())
                    self.assertTrue(view.stop.isVisible())
                    self.assertFalse(view.web_run.isEnabled())
                    self.assertFalse(view.desktop_run.isEnabled())
                    if surface == "web":
                        self.assertTrue(
                            w.runner.link.isVisible(), w.statusBar().currentMessage()
                        )
                        with urlopen(w.runner.url, timeout=3) as response:
                            html = response.read().decode()
                        self.assertIn("Calculate Shipping", html)
                        self.assertIn("Estimate Delivery", html)
                    else:
                        self.assertTrue(w.runner.link.isHidden())
                    browser.openUrl.assert_not_called()
                    self.assertFalse((service / "called").exists())
                    with patch.object(
                        QMessageBox,
                        "question",
                        return_value=QMessageBox.StandardButton.Yes,
                    ):
                        view.stop.click()
                    self.wait(lambda: not w.runner.busy and not w.runner.process)
                    self.assertTrue(w.runner.link.isHidden())
                    self.assertTrue(view.desktop_run.isEnabled())
                    self.assertTrue(view.web_run.isEnabled())
                    (service / "imported").unlink()
                    (service / "initialized").unlink()

    def test_reorder_only_pins_functions_through_the_move(self):
        with self.source.open("ab") as f:
            f.write(b"\ndef days(count: int): return count\n")
        w = self.launch()
        dialog = self.change_layout("Stack")
        self.assertIn("app.py · days", dialog.summary.toPlainText())
        self.assertNotIn("app.py:days", dialog.diff.toPlainText())
        self.approve(dialog)
        self.assertEqual(w.overview.plan["order"], [1, 0])
        self.assertEqual([card.target for card in w.overview.cards], [1, 0, 2])
        self.assertNotIn("app.py:days", (self.root / "hug.layout.toml").read_text())

    def layout_editor(self):
        view = self.window.overview
        view.settings.setFocus()
        QTest.keyClick(view.settings, KEY.Key_Return)
        dialog = self.app.activeModalWidget()
        self.wait(dialog.isActiveWindow)
        return dialog

    def test_keyboard_hide_last_visible_guard_and_restore_with_retained_group(self):
        w = self.launch()
        settings = self.root / "hug.layout.toml"
        root = self.layout_editor()
        self.assertFalse(hasattr(root, "shown"))
        root.reject()
        self.navigate("app.py")
        d = self.layout_editor()
        d.listing.setFocus()
        QTest.keyClick(d.listing, KEY.Key_Tab)
        self.assertTrue(d.shown.hasFocus())
        self.assertIn("calculate_shipping", d.shown.accessibleName())
        QTest.keyClick(d.shown, KEY.Key_Space)
        QTest.keyClick(d.shown, KEY.Key_Tab)
        self.assertTrue(d.group.hasFocus())
        QTest.keyClicks(d.group, "Rates")
        self.assertIn("Hidden", d.listing.item(0).text())
        d.listing.setFocus()
        QTest.keyClick(d.listing, KEY.Key_Down)
        self.assertFalse(d.shown.isEnabled())
        self.assertEqual(d.group.text(), "")
        d.propose.click()
        self.wait(d.ack.isEnabled)
        self.assertFalse(settings.exists())
        self.assertIn('hidden = ["app.py:calculate_shipping"]', d.diff.toPlainText())
        self.assertIn("Rates", d.diff.toPlainText())
        shown, hidden = d.summary.toPlainText().split("Hidden from")
        self.assertIn("estimate_delivery", shown)
        self.assertNotIn("calculate_shipping", shown)
        self.assertIn("calculate_shipping", hidden)
        d.back()
        d.listing.setCurrentRow(0)
        self.assertEqual(d.group.text(), "Rates")
        d.propose.click()
        self.approve(d)
        saved = settings.read_bytes()
        for scope in ("app.py", "project"):
            self.assertEqual(w.overview.scope, scope)
            self.assertEqual(w.overview.plan["layout"], "single")
            self.assertEqual([c.target for c in w.overview.cards], [1])
            self.assertEqual(len(w.targets), 2)
            dialog, _ = self.module_review("web", ["estimate_delivery"])
            QTest.keyClick(dialog, KEY.Key_Escape)
            self.wait(lambda: not w.runner.busy)
            self.assertIsNone(w.runner.process)
            self.navigate("project" if scope == "app.py" else "app.py")
        d = self.layout_editor()
        self.assertFalse(d.shown.isChecked())
        self.assertEqual(d.group.text(), "Rates")
        d.shown.click()
        d.propose.click()
        self.approve(d)
        self.assertEqual([c.target for c in w.overview.cards], [0, 1])
        self.assertEqual(w.overview.headings[0].text(), "Rates")
        w.overview.history.click()
        self.approve(self.app.activeModalWidget())
        self.assertEqual(settings.read_bytes(), saved)
        self.assertEqual([c.target for c in w.overview.cards], [1])
        self.assertEqual(self.source.read_bytes(), SHIPPING + DELIVERY)

    def test_grouped_order_grid_and_sidebar_use_only_visible_forms(self):
        with self.source.open("ab") as f:
            for name in ("days", "route", "region"):
                f.write(f"\ndef {name}(n: int): return n\n".encode())
        w = self.launch()
        self.navigate("app.py")
        d = self.layout_editor()
        d.layout_choice.setCurrentText("Grid")
        for index in (1, 3):
            d.listing.setCurrentRow(index)
            QTest.keyClicks(d.group, "Other tools")
        d.listing.setCurrentRow(4)
        d.shown.click()
        d.listing.setCurrentRow(1)
        d.up.click()
        self.assertEqual(d.group.text(), "Other tools")
        d.propose.click()
        self.wait(d.ack.isEnabled)
        self.assertEqual(d.payload["order"], [1, 0])
        self.assertIn("Other tools +", d.summary.toPlainText())
        self.approve(d)
        view = w.overview
        self.assertEqual([c.target for c in view.cards], [1, 3, 0, 2])
        self.assertEqual(
            [h.text() for h in view.headings.values()], ["Other tools", "Other tools +"]
        )
        self.assertEqual(view.columns, 2)
        self.assertLess(view.cards[1].y(), view.headings[0].y())
        d = self.layout_editor()
        d.layout_choice.setCurrentText("Sidebar")
        d.propose.click()
        self.assertNotIn("organization", d.payload)
        self.approve(d)
        nav = w.overview.nav
        self.assertEqual(list(nav.items), [1, 3, 0, 2])
        self.assertEqual(nav.items[0].parent().text(0), "Other tools +")
        self.assertEqual(nav.items[3].parent().text(0), "Other tools")
        QTest.keyClick(nav.search, KEY.Key_Return)
        for key, expected in ((KEY.Key_End, 2), (KEY.Key_Home, 1)):
            QTest.keyClick(nav.tree, key)
            self.assertIs(nav.tree.currentItem(), nav.items[expected])
            self.wait(lambda: not w.pending)
            self.assertEqual(w.overview.cards[0].target, expected)
        QTest.keyClick(nav.tree, KEY.Key_Left)
        self.assertIs(nav.tree.currentItem(), nav.items[1].parent())
        QTest.keyClick(nav.tree, KEY.Key_Return)
        self.assertFalse(nav.items[1].parent().isExpanded())
        QTest.keyClick(nav.tree, KEY.Key_Home)
        self.assertIs(nav.tree.currentItem(), nav.items[0])
        nav.search.setText("region")
        self.assertFalse(w.overview.cards)
        nav.search.setText("route")
        QTest.keyClick(nav.tree, KEY.Key_Home)
        self.assertIs(nav.tree.currentItem(), nav.items[3])
        self.wait(lambda: not w.pending)
        self.assertIn("Other tools › route", w.overview.notice.text())
        self.assertEqual(w.overview.cards[0].target, 3)

    def test_manual_all_hidden_repair_and_stale_reset(self):
        settings = self.root / "hug.layout.toml"
        settings.write_text(
            '# Keep this\n[modules."app.py"]\n'
            'hidden = ["app.py:calculate_shipping","app.py:estimate_delivery"]\n'
            'groups = { "app.py:estimate_delivery" = "Rates" }\n'
        )
        w = self.launch()
        view = self.navigate("app.py")
        self.assertFalse(view.cards)
        self.assertIn("No visible tools.", view.origin.text())
        self.assertIsNone(view.run_scope)
        d = self.layout_editor()
        self.assertEqual(d.listing.count(), 2)
        self.assertTrue(d.shown.isEnabled())
        d.shown.click()
        self.assertFalse(d.shown.isEnabled())
        d.propose.click()
        self.approve(d)
        self.assertEqual([c.target for c in w.overview.cards], [0])
        self.assertIn("One tool opens as a single form.", w.overview.origin.text())
        d = self.layout_editor()
        d.reset()
        d.propose.click()
        self.wait(d.ack.isEnabled)
        self.assertEqual(d.payload["organization"], {"hidden": [], "groups": {}})
        external = settings.read_bytes() + b"# Another editor\n"
        settings.write_bytes(external)
        d.ack.click()
        d.save.click()
        self.wait(lambda: not d.busy)
        self.assertFalse(d.save.isEnabled())
        self.assertTrue(d.status.text())
        self.assertEqual(settings.read_bytes(), external)
        d.reject()

    def test_file_organization_read_only(self):
        (self.root / "hug.layout.toml").write_text(
            '[modules."app.py"]\nhidden = ["app.py:calculate_shipping"]\n'
            'groups = { "app.py:estimate_delivery" = "Logistics" }\n'
        )
        w = self.launch("--source", source_argument(self.source))
        self.assertFalse(hasattr(w.overview, "settings"))
        self.assertEqual([c.target for c in w.overview.cards], [1])
        self.assertEqual(w.overview.headings[1].text(), "Logistics")

    def test_reset_repairs_renamed_member_order_visibility_and_group_together(self):
        settings = self.root / "hug.layout.toml"
        original = (
            b'# Keep this\n[modules."app.py"]\nlayout = "grid"\n'
            b'order = ["app.py:calculate_shipping"]\n'
            b'hidden = ["app.py:calculate_shipping"]\n'
            b'groups = { "app.py:calculate_shipping" = "Rates" }\n'
        )
        settings.write_bytes(original)
        renamed = SHIPPING.replace(b"calculate_shipping", b"shipping_rate") + DELIVERY
        self.source.write_bytes(renamed)
        w = self.launch()
        view = self.navigate("app.py")
        self.assertTrue(view.plan["warning"])
        self.assertIsNone(view.run_scope)
        d = self.layout_editor()
        d.reset()
        d.propose.click()
        self.wait(lambda: not d.busy)
        self.assertTrue(d.ack.isEnabled(), d.status.text())
        self.assertEqual(d.payload["organization"], {"groups": {}, "hidden": []})
        self.assertEqual(d.payload["order"], [])
        self.assertEqual(settings.read_bytes(), original)
        self.assertIn("shipping_rate", d.summary.toPlainText())
        self.assertIn("calculate_shipping", d.diff.toPlainText())
        self.approve(d)
        self.assertFalse(w.overview.plan["warning"])
        self.assertEqual(len(w.overview.cards), 2)
        self.assertTrue(settings.read_bytes().startswith(b"# Keep this\n"))
        self.assertNotIn("calculate_shipping", settings.read_text())
        self.assertEqual(self.source.read_bytes(), renamed)

    def test_narrow_group_caption_and_review_keep_full_accessible_name(self):
        from PySide6.QtGui import QAccessible

        group = "International" + "x" * 62 + "rates"
        (self.root / "hug.layout.toml").write_text(
            '[modules."app.py"]\nlayout = "sidebar"\n'
            'hidden = ["app.py:calculate_shipping"]\n'
            'groups = { "app.py:estimate_delivery" = "' + group + '" }\n'
        )
        w = self.launch()
        w.resize(360, 640)
        view = self.navigate("app.py")
        self.wait(
            lambda: view.width() <= 360 and not view.horizontalScrollBar().maximum()
        )
        self.assertLess(view.groups.y(), view.home.y())
        caption = QAccessible.queryAccessibleInterface(view.notice)
        self.assertIn(group, caption.text(QAccessible.Text.Name))
        self.assertIn("estimate_delivery", caption.text(QAccessible.Text.Name))
        self.assertNotIn(group, view.notice.text())
        d = self.layout_editor()
        self.assertLessEqual(d.width(), 360)
        d.listing.setCurrentRow(1)
        self.assertEqual(d.group.text(), group)
        d.reset()
        d.propose.click()
        self.wait(d.ack.isEnabled)
        self.assertLessEqual(d.width(), 360)
        self.assertIn(group, d.diff.toPlainText())
        d.reject()

    def test_narrow_keyboard_run_review_and_return_focus(self):
        from PySide6.QtGui import QAccessible
        from PySide6.QtWidgets import QDialogButtonBox, QPlainTextEdit

        w = self.launch()
        w.resize(360, 640)
        view = w.overview
        self.wait(lambda: view.width() <= 360)
        self.assertEqual(view.horizontalScrollBar().maximum(), 0)
        self.assertTrue(view.cards[0].edit.hasFocus())
        QTest.keyClick(self.app.focusWidget(), KEY.Key_Backtab, Qt.ShiftModifier)
        self.assertTrue(view.web_run.hasFocus())
        ax = QAccessible.queryAccessibleInterface
        self.assertIn("app.py", ax(view.web_run).text(QAccessible.Text.Name))
        QTest.keyClick(view.web_run, KEY.Key_Return)
        self.wait(lambda: self.app.activeModalWidget() is not None)
        d = self.app.activeModalWidget()
        self.wait(d.approve.hasFocus)
        self.assertLessEqual(d.width(), 360)
        for item in d.findChildren(QLabel):
            self.assertGreaterEqual(item.height(), item.heightForWidth(item.width()))
        start = d.buttons.button(QDialogButtonBox.StandardButton.Save)
        self.assertTrue(ax(start).state().disabled)
        self.assertFalse(ax(d.approve).state().checked)
        QTest.keyClick(d.approve, KEY.Key_Backtab, Qt.ShiftModifier)
        tools = d.findChild(QPlainTextEdit)
        self.assertTrue(ax(tools).state().focused)
        self.assertTrue(ax(tools).state().readOnly)
        self.assertIn("estimate_delivery", ax(tools).text(QAccessible.Text.Value))
        QTest.keyClick(tools, KEY.Key_Tab)
        self.assertTrue(d.approve.hasFocus())
        QTest.keyClick(d.approve, KEY.Key_Space)
        self.assertTrue(ax(d.approve).state().checked)
        self.assertFalse(ax(start).state().disabled)
        QTest.keyClick(d.approve, KEY.Key_Escape)
        self.wait(lambda: not w.runner.busy)
        w.activateWindow()
        self.wait(view.web_run.hasFocus)
        self.assertIsNone(w.runner.process)

    def test_sidebar_end_shows_selected_row_with_module_identity(self):
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QAccessible

        for folder in ("a", "b", "c"):
            path = self.root / folder / "tools"
            path.mkdir(parents=True)
            (path / "service.py").write_bytes(b"def sum(x: int, y: int): return x+y\n")
        w = self.launch()
        w.resize(800, 640)
        view = w.overview
        tree = view.nav.tree
        self.wait(lambda: view.width() <= 800)
        QTest.keyClick(view.nav.search, KEY.Key_Return)
        self.assertTrue(tree.hasFocus())
        QTest.keyClick(tree, KEY.Key_End)
        self.wait(lambda: view.cards and not w.pending)
        item = QAccessible.queryAccessibleInterface(tree).focusChild()
        self.assertIn("c/tools/service.py", item.text(QAccessible.Text.Name))

        def shown():
            row = tree.visualItemRect(tree.currentItem())
            pos = tree.viewport().mapTo(view.viewport(), row.topLeft())
            return view.viewport().rect().contains(QRect(pos, row.size()))

        self.wait(shown)


if __name__ == "__main__":
    unittest.main()

"""Native chooser checks against the installed editor, with discovery tripwires."""

import os
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton

from hug_studio.chooser import Chooser
from hug_studio.desktop import Studio
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop
from qt_project_tree import REGISTRATIONS
from test_rescan_runtime import ADDED, PAGE
from test_runtime import HUG, NAME, SUFFIX, TRIPWIRE, protocol_args, source_argument

KEY = Qt.Key


class Selection(unittest.TestCase):
    wait = qt_desktop.Desktop.wait

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.root / "file.py"
        self.other = self.root / "earlier.py"
        self.source.write_bytes(TRIPWIRE)
        self.requests = []

    def project(self, *, single=False, deferred=False):
        scope = (
            ["--source", source_argument(self.source), "--function", NAME]
            if single
            else ["--project", str(self.root)]
        )
        self.session = self.enterContext(
            Session(
                HUG.with_name("hug-studio" + SUFFIX),
                [*scope, "--hug", str(HUG), *protocol_args()],
                native=True,
            )
        )
        if deferred:
            self.assertTrue(self.session.request("project_tree", module="")["deferred"])
        self.targets = self.session.request("project")["targets"]

    def dialog(self, *, active=None, dirty=False, delayed=False, cleanup=True):
        def request(op, payload, callback):
            self.requests.append((op, payload, callback))
            self.assertEqual((op, payload), ("rescan", {}))
            if delayed:
                return
            try:
                result = self.session.request(op, **payload)
            except StudioError as error:
                callback(None, str(error))
            else:
                callback(result, None)

        d = Chooser(None, self.targets, active, request, allow_new=True, dirty=dirty)
        if cleanup:
            self.addCleanup(d.close)
        d.open()
        self.app.processEvents()
        self.assertTrue(d.search.hasFocus())
        return d

    def create_buttons(self, d):
        return {
            b.text(): b
            for b in d.findChildren(QPushButton)
            if b.text().startswith("New ")
        }

    def test_keyboard_filter_preserves_ids_without_requests(self):
        self.other.write_bytes(ADDED)
        self.project()
        active = next(i for i, t in enumerate(self.targets) if t["name"] == NAME)
        copy = deepcopy(self.targets)
        d = self.dialog(active=active)
        self.assertFalse(d.registration.isVisible())
        self.assertEqual(d.selected, active)
        d.listing.clearSelection()
        self.assertFalse(d.open_button.isEnabled())
        self.assertIsNone(d.selected)
        d.listing.currentItem().setSelected(True)
        self.assertIn("file.py:", d.preview.text())
        self.assertIn(NAME, d.preview.text())
        self.assertNotIn("private-canary", d.preview.text())
        QTest.keyClicks(d.search, "no matches")
        self.assertIsNone(d.selected)
        self.assertFalse(d.open_button.isEnabled())
        QTest.keyClick(d.search, KEY.Key_Return)
        self.assertTrue(d.isVisible())
        d.search.clear()
        self.assertEqual(d.selected, active)
        QTest.keyClicks(d.search, "EARLIER.PY")
        self.assertEqual(d.targets[d.selected]["name"], "quote")
        QTest.keyClick(d.search, KEY.Key_Tab)
        self.assertTrue(d.listing.hasFocus())
        QTest.keyClick(d.listing, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(d.targets[d.selected]["file"], "earlier.py")
        self.assertEqual(d.targets, copy)
        self.assertFalse(self.requests)

    def test_registration_keyboard_combines_search_and_restores_selection(self):
        self.source.write_bytes(REGISTRATIONS)
        self.project()
        active = next(i for i, t in enumerate(self.targets) if t["name"] == "plain")
        d = self.dialog(active=active)
        menu = d.registration
        self.assertTrue(menu.isVisible())
        interface = QAccessible.queryAccessibleInterface(menu)
        self.assertIn(
            "Registration",
            [item.text(QAccessible.Text.Name) for item, _ in interface.relations()],
        )
        self.assertIn(
            "direct registrations", interface.text(QAccessible.Text.Description)
        )
        self.assertEqual(menu.currentText(), "All entries")
        QTest.keyClick(d.search, KEY.Key_Tab)
        self.assertTrue(menu.hasFocus())
        QTest.keyClick(menu, KEY.Key_Down)
        self.assertEqual(menu.currentText(), "Direct registrations")
        self.assertIn("4 of 5", d.status.text())
        for surface, name in (
            ("CLI", "estimate"),
            ("GET", "estimate"),
            ("PAGE", "home"),
            ("POST", "submit"),
            ("STREAM", "changes"),
            ("UI", "estimate"),
        ):
            QTest.keyClick(menu, KEY.Key_Down)
            self.assertEqual(menu.currentText(), surface)
            self.assertIn("1 of 5", d.status.text())
            self.assertEqual(d.targets[d.selected]["name"], name)
        QTest.keyClick(menu, KEY.Key_Backtab)
        self.assertTrue(d.search.hasFocus())
        QTest.keyClicks(d.search, "plain")
        self.assertIsNone(d.selected)
        QTest.keyClick(d.search, KEY.Key_Return)
        self.assertTrue(d.isVisible())
        d.search.clear()
        self.assertEqual(d.targets[d.selected]["name"], "estimate")
        QTest.keyClick(d.search, KEY.Key_Tab)
        QTest.keyClick(menu, KEY.Key_Home)
        self.assertEqual(d.selected, active)
        QTest.keyClick(menu, KEY.Key_Tab)
        self.assertTrue(d.listing.hasFocus())
        QTest.keyClick(d.listing, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(d.selected, active)
        self.assertFalse(self.requests)
        self.assertEqual(set(self.root.iterdir()), {self.source})

    def test_registration_rescan_does_not_redirect_on_failure_removal_or_change(self):
        self.project()
        d = self.dialog(active=0, dirty=True)
        self.other.write_bytes(REGISTRATIONS)
        d.refresh.click()
        menu = d.registration
        self.assertTrue(menu.isVisible())
        d.search.setText("earlier")
        menu.setCurrentText("GET")
        chosen = d.selected
        self.assertEqual(d.targets[chosen]["name"], "estimate")
        self.other.write_bytes(b"def broken(")
        d.refresh.click()
        self.assertFalse(menu.isEnabled())
        self.assertIsNone(d.selected)
        self.other.write_bytes(REGISTRATIONS.replace(b"weight", b"mass"))
        d.refresh.click()
        self.assertTrue(menu.isEnabled())
        self.assertEqual(menu.currentText(), "GET")
        self.assertEqual(d.search.text(), "earlier")
        self.assertEqual(d.selected, chosen)
        self.assertIn("Updated", d.preview.text())
        # Still the same function and file, but its GET registration is gone.
        self.other.write_bytes(REGISTRATIONS.replace(b"@hug.get", b"@hug.put"))
        d.refresh.click()
        self.assertEqual(menu.currentText(), "All entries")
        self.assertIn("no longer available", d.status.text())
        self.assertIsNone(d.selected)
        QTest.keyClick(d.search, KEY.Key_Return)
        self.assertTrue(d.isVisible())
        menu.setCurrentText("Direct registrations")
        self.assertIsNotNone(d.selected)
        self.other.unlink()
        d.refresh.click()
        self.assertFalse(menu.isVisible())
        self.assertFalse(menu.title.isVisible())
        self.assertIsNone(d.selected)
        self.assertFalse(d.open_button.isEnabled())
        self.assertIn("draft", d.status.text())
        self.assertEqual(set(self.root.iterdir()), {self.source})

    def test_full_discovery_preserves_identity_when_a_registration_moves(self):
        for index in range(256):
            (self.root / f"entry{index}.py").write_text("# No functions\n")
        self.source.write_bytes(REGISTRATIONS)
        self.project(deferred=True)
        d = self.dialog()
        d.registration.setCurrentText("GET")
        selected = d.selected
        self.assertEqual(d.targets[selected]["name"], "estimate")
        get = b'@hug.get("/estimate-get")\n'
        self.source.write_bytes(
            REGISTRATIONS.replace(get, b"").replace(b"def plain", get + b"def plain")
        )
        d.refresh.click()
        self.assertEqual(d.registration.currentText(), "GET")
        self.assertIn("1 of 5", d.status.text())
        self.assertIsNone(d.selected)
        QTest.keyClick(d.search, KEY.Key_Return)
        self.assertTrue(d.isVisible())
        self.source.write_bytes(REGISTRATIONS)
        d.refresh.click()
        self.assertEqual(d.selected, selected)
        self.assertFalse((self.root / "imported").exists())

    def test_return_without_platform_tree_activation(self):
        self.project()
        for key in (KEY.Key_Return, KEY.Key_Enter):
            with self.subTest(key=key):
                d = self.dialog(active=0)
                d.listing.setFocus()
                d.listing.itemActivated.disconnect(d.accept)
                d.listing.clearSelection()
                QTest.keyClick(d.listing, key)
                self.assertTrue(d.isVisible())
                d.listing.currentItem().setSelected(True)
                QTest.keyClick(d.listing, key)
                self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
                self.assertEqual(d.selected, 0)
        self.assertFalse(self.requests)

    def test_refresh_while_editing_preserves_the_current_draft_and_undo(self):
        self.project()
        w = self.window = Studio(self.session)
        w.watch.stop()

        def dispose():
            w.preview_timer.stop()
            w.hide()
            w.pool.waitForDone()
            w.deleteLater()
            self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        self.addCleanup(dispose)
        w.show()
        self.wait(lambda: w.draft and not w.pending)
        w.change("@button", "button", "Get estimate")
        draft = w.draft
        self.assertTrue(draft.dirty)
        self.other.write_bytes(ADDED)
        timer = QTimer(w)
        attempts = 0
        selected = []

        def refresh_active():
            nonlocal attempts
            dialog = self.app.activeModalWidget()
            if not isinstance(dialog, Chooser):
                return
            attempts += 1
            if attempts == 1:
                dialog.refresh.click()
            elif dialog.refresh.isEnabled():
                timer.stop()
                selected.append(dialog.selected)
                if dialog.selected is None:
                    dialog.reject()
                else:
                    dialog.accept()
            elif attempts > 500:
                timer.stop()
                dialog.reject()

        # Open is modal. Refresh completes through the real queued callback.
        timer.timeout.connect(refresh_active)
        timer.start(10)
        with patch.object(w, "discard_ok", return_value=False) as discard:
            w.choose_action.trigger()
            discard.assert_not_called()
        self.assertEqual(selected, [0])
        self.assertEqual(w.targets[1]["name"], "quote")
        self.assertEqual(w.target, 0)
        self.assertIs(w.draft, draft)
        self.assertEqual(draft.overrides, {"button": "Get estimate"})
        self.assertTrue(draft.can_undo)
        w.history("undo")
        self.assertFalse(draft.dirty)
        self.assertEqual(set(self.root.iterdir()), {self.source, self.other})

    def test_added_updated_retired_and_restored_do_not_redirect_a_draft(self):
        self.project()
        d = self.dialog(active=0, dirty=True)
        self.assertFalse(self.create_buttons(d))
        self.other.write_bytes(ADDED)
        d.refresh.click()
        self.assertEqual(d.selected, 0)
        self.assertIn("1 added", d.status.text())
        self.assertIn("Draft", d.preview.text())
        self.assertEqual(d.targets[1]["name"], "quote")
        self.assertEqual(d.listing.topLevelItem(1).text(3), "New")
        self.source.write_bytes(PAGE)
        d.refresh.click()
        self.assertEqual(d.selected, 0)
        self.assertIn("Updated", d.preview.text())
        self.assertIn("page", d.listing.currentItem().text(2))
        self.source.write_bytes(PAGE.replace(NAME.encode(), b"renamed"))
        d.refresh.click()
        self.assertIsNone(d.selected)
        self.assertFalse(d.open_button.isEnabled())
        self.assertTrue(d.targets[0]["removed"])
        self.assertIn("1 removed", d.status.text())
        self.assertIn("no longer", d.status.text())
        self.assertIn("draft", d.status.text())
        self.assertNotIn(NAME, d.preview.text())
        QTest.keyClick(d.search, KEY.Key_Return)
        self.assertTrue(d.isVisible())
        self.source.write_bytes(TRIPWIRE)
        d.refresh.click()
        self.assertEqual(d.selected, 0)
        self.assertEqual(d.targets[0], self.targets[0])
        self.assertTrue(d.targets[2]["removed"])
        self.assertEqual(set(self.root.iterdir()), {self.source, self.other})
        self.assertEqual(self.source.read_bytes(), TRIPWIRE)

    def test_failure_clears_stale_selection_and_retry_keeps_query(self):
        self.project()
        d = self.dialog()
        d.search.setText("shipping")
        self.other.write_bytes(b"def broken( # private-canary")
        d.refresh.click()
        self.assertTrue(d.refresh.hasFocus())
        self.assertIsNone(d.selected)
        self.assertEqual(d.listing.topLevelItemCount(), 0)
        self.assertFalse(d.open_button.isEnabled())
        self.assertFalse(any(b.isEnabled() for b in self.create_buttons(d).values()))
        self.assertNotIn("private-canary", d.status.text())
        self.assertIn("previous list", d.status.text())
        d.accept()
        self.assertTrue(d.isVisible())
        self.other.write_bytes(ADDED)
        QTest.keyClick(d.refresh, KEY.Key_Space)
        self.assertTrue(d.search.hasFocus())
        self.assertEqual(d.search.text(), "shipping")
        self.assertEqual(d.selected, 0)
        self.assertTrue(all(b.isEnabled() for b in self.create_buttons(d).values()))
        self.assertIn("1 added", d.status.text())
        self.assertEqual(len(self.requests), 2)

    def test_escape_ignores_late_scan_and_empty_scope_never_opens_another_function(
        self,
    ):
        self.project(single=True)
        d = self.dialog(active=0, delayed=True, cleanup=False)
        d.refresh.click()
        self.assertFalse(d.refresh.isEnabled())
        self.assertFalse(d.open_button.isEnabled())
        self.assertFalse(any(b.isEnabled() for b in self.create_buttons(d).values()))
        self.assertIsNone(d.selected)
        d.refresh.click()
        self.assertEqual(len(self.requests), 1)
        QTest.keyClick(d, KEY.Key_Escape)
        self.assertEqual(d.result(), QDialog.DialogCode.Rejected)
        d.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.other.write_bytes(ADDED)
        self.source.write_bytes(ADDED)
        result = self.session.request("rescan")
        later = self.dialog(active=0)
        later.search.setText("shipping")
        self.requests[0][2](result, None)
        self.assertEqual(later.selected, 0)
        self.assertTrue(later.refresh.isEnabled())
        self.assertEqual(later.search.text(), "shipping")
        later.refresh.click()
        self.assertEqual(len(later.targets), 1)
        self.assertEqual(later.listing.topLevelItemCount(), 0)
        self.assertIn("1 removed", later.status.text())
        self.assertIsNone(later.selected)
        self.source.write_bytes(ADDED + TRIPWIRE)
        later.refresh.click()
        self.assertEqual(later.selected, 0)
        self.assertEqual(len(later.targets), 1)
        self.assertIn("1 added", later.status.text())

    def test_reassigned_ids_and_partial_replies_fail_closed(self):
        self.project()
        d = self.dialog(delayed=True)
        valid = self.session.request("rescan")
        for bad in (
            None,
            {},
            dict(valid, version=2),
            dict(valid, targets=[]),
            dict(valid, targets=[self.targets[0], self.targets[0]]),
            dict(valid, targets=[dict(self.targets[0], fields=None)]),
            dict(valid, targets=[dict(self.targets[0], name="wrong")]),
            dict(valid, recovery="incomplete"),
        ):
            d.refresh.click()
            self.requests[-1][2](bad, None)
            self.assertIsNone(d.selected)
            self.assertFalse(d.open_button.isEnabled())
            self.assertIs(self.targets, d.targets)
            self.assertIn("verify", d.status.text())
        d.refresh.click()
        self.requests[-1][2](valid, None)
        self.assertEqual(d.selected, 0)

    def test_recovery_takes_priority_over_open_and_create(self):
        self.project()
        d = self.dialog()
        name = ".guibuilder-" + "a" * 32 + ".tmp"
        (self.root / name).write_text("private-canary")
        d.refresh.click()
        self.assertEqual(d.result(), Chooser.RECOVERY)
        self.assertIsNone(d.selected)
        self.assertEqual(d.recovery, [name])
        self.assertNotIn("private-canary", d.status.text())

    def test_empty_project_refresh_and_creation_actions(self):
        self.source.unlink()
        self.project()
        for title, result in (
            ("New page", Chooser.NEW_PAGE),
            ("New function", Chooser.NEW_FUNCTION),
        ):
            d = self.dialog()
            self.assertIsNone(d.selected)
            self.assertFalse(d.open_button.isEnabled())
            self.create_buttons(d)[title].click()
            self.assertEqual(d.result(), result)
        d = self.dialog()
        self.source.write_bytes(TRIPWIRE)
        d.refresh.click()
        self.assertEqual(d.selected, 0)
        QTest.keyClick(d.search, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(list(self.root.iterdir()), [self.source])


if __name__ == "__main__":
    unittest.main()

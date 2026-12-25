"""Compare pending drafts with real external edits in a disposable desktop project."""

import json
import os
import sys
import tomllib
import unittest
from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QTableWidget,
    QTabWidget,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop as qt
from qt_page_conflict import APP, AUTH
from test_runtime import NAME
from test_site_runtime import STYLED

BUTTON = QDialogButtonBox.StandardButton
WEIGHT = b"[calculate_shipping.fields.weight]\n"
FILTERS = (
    b"import hug\nfrom typing import Literal\n"
    + qt.MARKER
    + b"""
def stock(*, category: Literal["Books", "Tools"]="Books"):
    raise AssertionError("no reads")

@hug.page("/")
def home():
    return hug.column(
        hug.heading("Loan desk"),
        hug.table(stock, columns=["title"], filters=["category"]),
    )
"""
)
SHARED = (
    b"import hug\n"
    + qt.MARKER
    + b"""
def banner():
    return hug.text("Use the front door")

@hug.page("/")
def home():
    return hug.column(hug.heading("Pickup"), banner())
"""
)


class Compare(unittest.TestCase):
    wait = qt.Desktop.wait
    compare = qt.Desktop.compare
    reapply = qt.Desktop.reapply
    type_text = qt.Desktop.type_text

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Use a fresh offscreen process.")

    def start(self, *, page=False, source=None, settings=None):
        example, name = (
            ("board/board.py", "home") if page else ("express/file.py", NAME)
        )
        w = qt.Desktop.open(self, example, name)
        w.watch.stop()
        self.addCleanup(self.close_dialog)
        self.addCleanup(self.no_import)
        self.toml = self.path.with_suffix(".hug.toml")
        if source is not None:
            self.path.write_bytes(source)
            if b"from auth import" in source:
                self.path.with_name("auth.py").write_bytes(AUTH)
        if settings is not None:
            self.toml.write_bytes(settings)
        if source is not None or settings is not None:
            w.reload()
            self.wait(lambda: not w.pending and not w.loading)
            self.assertFalse(w.conflict, w.statusBar().currentMessage())
        if page:
            w.select("0.0")
            self.type_text("text", "Draft")
        return w

    def close_dialog(self):
        if dialog := self.app.activeModalWidget():
            dialog.reject()

    def no_import(self):
        self.assertFalse(self.path.with_name("imported").exists())
        self.assertFalse(self.path.with_name("board.sqlite3").exists())

    def note(self, dialog):
        return dialog.findChild(QLabel).text()

    def conflicts(self, dialog):
        table = dialog.findChild(QTableWidget)
        self.assertTrue(table.isVisible())
        self.assertEqual(table.accessibleName(), "Conflicting settings")
        self.assertEqual(table.editTriggers(), QTableWidget.EditTrigger.NoEditTriggers)
        self.assertEqual(
            [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())],
            ["Property", "On disk", "Your draft"],
        )
        return [
            tuple(table.item(row, col).text() for col in range(3))
            for row in range(table.rowCount())
        ]

    def saved_button(self, dialog):
        self.assertIn("without another review or file write", self.note(dialog))
        self.assertNotIn("Undo", self.note(dialog))
        buttons = dialog.findChild(QDialogButtonBox)
        self.assertTrue(buttons.button(BUTTON.Cancel).isDefault())
        accept = [
            b
            for b in buttons.buttons()
            if buttons.buttonRole(b) == QDialogButtonBox.ButtonRole.AcceptRole
        ]
        self.assertEqual([b.text() for b in accept], ["Use saved settings"])
        return accept[0]

    def save(self, review):
        w = self.window
        button = review.findChild(QDialogButtonBox).button(BUTTON.Save)
        self.assertTrue(button.isEnabled())
        button.click()
        self.wait(lambda: not w.saving and not w.pending)

    def blocked(self, disk):
        w = self.window
        draft = w.draft.overrides
        self.path.write_bytes(disk)
        dialog = self.compare()
        self.assertIsNone(dialog.candidate)
        self.assertEqual(
            [b.text() for b in dialog.findChild(QDialogButtonBox).buttons()],
            ["Keep draft"],
        )
        notice = self.note(dialog)
        self.assertTrue(notice)
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        self.assertTrue(w.conflict)
        self.assertTrue(w.draft.dirty)
        self.assertEqual(w.draft.overrides, draft)
        self.assertEqual(self.path.read_bytes(), disk)
        self.assertFalse(w.review_action.isEnabled())
        return notice

    def test_disk_removal_and_local_addition_in_one_field(self):
        w = self.start(settings=WEIGHT + b'hint = "Old"\n')
        self.type_text("label", "Box mass")
        self.toml.write_bytes(b'[calculate_shipping]\nbutton = "Price" # keep\n')
        d = self.compare()
        self.assertNotIn("Both versions", self.note(d))
        self.assertIsNone(d.findChild(QTableWidget))
        fields = {
            p.accessibleName(): json.loads(p.toPlainText())
            for p in d.findChildren(QPlainTextEdit)
            if p.isReadOnly()
        }
        self.assertEqual(fields["When opened"], {"fields": {"weight": {"hint": "Old"}}})
        self.assertEqual(fields["On disk"], {"button": "Price"})
        self.assertEqual(fields["Your draft"], w.draft.overrides)
        expected = {"button": "Price", "fields": {"weight": {"label": "Box mass"}}}
        self.assertEqual(d.candidate, expected)
        self.save(self.reapply(d))
        self.assertEqual(tomllib.loads(self.toml.read_text()), {NAME: expected})
        self.assertIn(b"# keep", self.toml.read_bytes())
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_delete_conflicting_property_keeps_new_sibling(self):
        w = self.start(settings=WEIGHT + b'label = "Original"\n')
        w.reset_action.trigger()
        self.wait(lambda: not w.pending and not w.preview_timer.isActive())
        self.assertEqual(w.draft.overrides, {})
        disk = WEIGHT + b'label = "Competing"\nhint = "New" # keep\n'
        self.toml.write_bytes(disk)
        d = self.compare()
        self.assertIn("fields.weight.label", self.note(d))
        self.assertEqual(
            self.conflicts(d), [("fields.weight.label", '"Competing"', "Removed")]
        )
        self.assertEqual(d.candidate, {"fields": {"weight": {"hint": "New"}}})
        review = self.reapply(d)
        self.assertIn(
            '-label = "Competing"', review.findChild(QPlainTextEdit).toPlainText()
        )
        self.assertEqual(self.toml.read_bytes(), disk)
        self.save(review)
        self.assertEqual(
            self.toml.read_bytes(), disk.replace(b'label = "Competing"\n', b"")
        )

    def test_multiple_conflicts_show_disk_removal_and_literal_removed(self):
        w = self.start(settings=WEIGHT + b'label = "Parcel"\nhint = "Weight"\n')
        self.type_text("label", "Removed")
        self.type_text("hint", "Use pounds")
        competing = "Different unit " * 6
        disk = WEIGHT + f'hint = "{competing}"\n'.encode()
        self.toml.write_bytes(disk)
        d = self.compare()
        self.assertIn("Both versions changed 2 settings", self.note(d))
        self.assertEqual(
            self.conflicts(d),
            [
                ("fields.weight.hint", json.dumps(competing), '"Use pounds"'),
                ("fields.weight.label", "Removed", '"Removed"'),
            ],
        )
        tabs = d.findChild(QTabWidget)
        self.assertEqual(
            [tabs.tabText(i) for i in range(tabs.count())],
            ["Conflicts", "All settings"],
        )
        d.resize(360, 490)
        self.app.processEvents()
        table = d.findChild(QTableWidget)
        self.assertTrue(d.rect().contains(d.findChild(QDialogButtonBox).geometry()))
        self.assertTrue(table.isVisible())
        table.setFocus()
        self.wait(table.hasFocus)
        QTest.keyClick(table, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
        self.wait(lambda: tabs.currentIndex() == 1)
        values = {
            view.accessibleName(): json.loads(view.toPlainText())
            for view in d.findChildren(QPlainTextEdit)
            if view.isVisible() and view.isReadOnly()
        }
        self.assertEqual(values["On disk"]["fields"]["weight"]["hint"], competing)
        self.assertEqual(values["Your draft"], w.draft.overrides)
        QTest.keyClick(d, Qt.Key.Key_Escape)
        self.assertTrue(w.draft.dirty and w.conflict)
        self.assertEqual(self.toml.read_bytes(), disk)

    def test_independent_removals_restore_defaults(self):
        w = self.start(settings=WEIGHT + b'label = "Parcel"\nhint = "Weight"\n')
        self.type_text("label", "Weight")
        self.assertEqual(w.draft.overrides, {"fields": {"weight": {"hint": "Weight"}}})
        self.toml.write_bytes(WEIGHT + b'label = "Parcel"\n')
        d = self.compare()
        self.assertNotIn("Both versions", self.note(d))
        self.assertEqual(d.candidate, {})
        self.save(self.reapply(d))
        self.assertFalse(w.draft.dirty)
        self.assertFalse(self.toml.exists() and self.toml.read_bytes().strip())

    def test_order_conflict_preserves_exact_permutation_and_undo(self):
        w = self.start()
        w.move("weight", 1)
        self.wait(lambda: not w.pending and not w.preview_timer.isActive())
        disk = b'[calculate_shipping]\norder = ["speed", "weight", "international"]\nbutton = "Web"\n'
        self.toml.write_bytes(disk)
        d = self.compare()
        self.assertIn("Both versions changed order", self.note(d))
        expected = {"order": ["international", "weight", "speed"], "button": "Web"}
        self.assertEqual(d.candidate, expected)
        self.assertEqual(
            self.conflicts(d),
            [
                (
                    "order",
                    json.dumps(tomllib.loads(disk.decode())[NAME]["order"]),
                    json.dumps(expected["order"]),
                )
            ],
        )
        review = self.reapply(d)
        review.reject()
        self.wait(lambda: not w.saving)
        w.undo_action.trigger()
        self.wait(lambda: not w.pending and not w.preview_timer.isActive())
        self.assertEqual(w.draft.overrides, tomllib.loads(disk.decode())[NAME])
        self.assertFalse(w.draft.dirty)
        self.assertEqual(self.toml.read_bytes(), disk)
        w.redo_action.trigger()
        self.wait(lambda: not w.pending and not w.preview_timer.isActive())
        self.assertEqual(w.draft.overrides, expected)
        qt.Desktop.review(self, "international")
        self.assertEqual(tomllib.loads(self.toml.read_text()), {NAME: expected})

    def test_same_settings_clear_conflict_without_review_or_write(self):
        w = self.start()
        self.type_text("label", "Mass")
        disk = WEIGHT + b"label='Mass' # external spelling\n"
        self.toml.write_bytes(disk)
        d = self.compare()
        self.assertEqual(d.candidate, w.draft.overrides)
        self.saved_button(d).click()
        self.wait(lambda: not w.pending and not w.loading)
        self.assertFalse(w.saving or w.conflict or w.draft.dirty)
        self.assertFalse(w.undo_action.isEnabled())
        self.assertIn("saved settings", w.statusBar().currentMessage())
        self.assertIsNone(self.app.activeModalWidget())
        self.assertEqual(self.toml.read_bytes(), disk)

    def test_saved_settings_rechecks_disk_before_clearing_draft(self):
        w = self.start()
        self.type_text("label", "Mass")
        previous = w.draft.opened["revision"]
        draft = w.draft.overrides
        disk = (
            b'[calculate_shipping]\nbutton = "Quote"\n' + WEIGHT + b'label = "Mass"\n'
        )
        self.toml.write_bytes(disk)
        d = self.compare()
        self.assertEqual(d.candidate, draft | {"button": "Quote"})
        button = self.saved_button(d)
        latest = disk.replace(b"Quote", b"Recalculate")
        self.toml.write_bytes(latest)
        button.click()
        self.wait(lambda: not w.loading and not w.pending)
        self.assertTrue(w.draft.dirty and w.conflict)
        self.assertEqual(w.draft.overrides, draft)
        self.assertEqual(w.draft.opened["revision"], previous)
        self.assertEqual(self.toml.read_bytes(), latest)
        self.saved_button(self.compare()).click()
        self.wait(lambda: not w.loading and not w.pending)
        self.assertFalse(w.draft.dirty or w.conflict)
        self.assertEqual(w.draft.overrides, draft | {"button": "Recalculate"})
        self.assertEqual(self.toml.read_bytes(), latest)
        self.assertIsNone(self.app.activeModalWidget())

    def test_second_changes_during_compare_and_review_keep_local_draft(self):
        w = self.start()
        self.type_text("label", "Mass")
        local = w.draft.overrides
        previous = w.draft.opened["revision"]
        disk = b'[calculate_shipping]\nbutton = "First"\n'
        self.toml.write_bytes(disk)
        dialog = self.compare()
        second = disk.replace(b"First", b"Second")
        self.toml.write_bytes(second)
        closed = []
        dialog.destroyed.connect(lambda: closed.append(True))
        dialog.accept()
        self.wait(lambda: not w.pending and not w.loading)
        self.assertTrue(w.conflict)
        self.assertEqual(w.draft.overrides, local)
        self.assertEqual(w.draft.opened["revision"], previous)
        self.assertEqual(self.toml.read_bytes(), second)
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertTrue(closed, "A closed comparison retained its draft and controls")
        review = self.reapply(self.compare())
        self.assertEqual(w.draft.overrides, local | {"button": "Second"})
        third = disk.replace(b"First", b"Third")
        self.toml.write_bytes(third)
        self.save(review)
        self.assertIn("changed", w.statusBar().currentMessage())
        self.assertTrue(w.draft.dirty)
        self.assertEqual(self.toml.read_bytes(), third)
        final = self.compare()
        expected = local | {"button": "Third"}
        self.assertEqual(final.candidate, expected)
        self.assertNotIn("Both versions", self.note(final))
        self.save(self.reapply(final))
        self.assertEqual(tomllib.loads(self.toml.read_text()), {NAME: expected})
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_new_input_type_blocks_standalone_form(self):
        self.start()
        self.type_text("label", "Mass")
        notice = self.blocked(self.original.replace(b"weight: float", b"weight: str"))
        self.assertIn("input “weight”", notice)

    def test_new_choice_default_blocks_standalone_form(self):
        w = self.start()
        self.assertEqual(w.draft.opened["preview_choices"], {"speed": 0})
        self.type_text("label", "Mass")
        notice = self.blocked(self.original.replace(b'= "standard"', b'= "express"'))
        self.assertIn("input “speed”", notice)

    def test_new_filter_default_blocks_page_heading(self):
        w = self.start(page=True, source=FILTERS)
        table = w.draft.opened["page"]["root"]["children"][1]
        self.assertEqual(table["preview_filters"][0]["default"], "Books")
        notice = self.blocked(FILTERS.replace(b'="Books"', b'="Tools"'))
        self.assertIn("table filter “category” changed on layer 0.1", notice)

    def test_new_input_type_blocks_page_heading(self):
        self.start(page=True)
        notice = self.blocked(
            self.original.replace(b"text: Annotated[str, hug.NonEmpty()]", b"text: int")
        )
        self.assertIn("form input “text” changed on layer 0.1", notice)

    def test_changed_heading_identifies_layer(self):
        self.start(page=True)
        notice = self.blocked(self.original.replace(b"Post board", b"Town board"))
        self.assertIn("text changed on layer 0.0 (heading)", notice)

    def test_guarded_page_remains_ineligible_when_only_comment_changes(self):
        w = self.start(page=True, source=APP)
        self.assertEqual(w.draft.opened["actor"]["name"], "identify")
        self.assertIn("guarded", self.blocked(APP + b"# unchanged guard\n"))

    def test_shared_page_remains_ineligible_when_only_comment_changes(self):
        w = self.start(page=True, source=SHARED)
        self.assertTrue(w.draft.opened["shared"])
        self.assertIn("shared", self.blocked(SHARED + b"# unchanged section\n"))

    def test_changed_site_presentation_blocks_page_draft(self):
        w = self.start(page=True, source=STYLED)
        self.assertEqual(w.draft.opened["site"]["accent"], "#245c90")
        notice = self.blocked(STYLED.replace(b"#245c90", b"#174752"))
        self.assertIn("site accent changed", notice)


if __name__ == "__main__":
    unittest.main()

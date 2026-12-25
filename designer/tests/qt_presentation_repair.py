"""Offscreen companion recovery with the installed editor and temporary projects."""

import os
import sys
import tempfile
import tomllib
import unittest
from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QWidget

from hug_studio.presentation_repair import PresentationRepair
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_repair_runtime import DISCARD, REMAP, SAVED, TRIPWIRE
from test_runtime import HUG, NAME, SUFFIX, protocol_args, source_argument

KEY = Qt.Key
PYTHON = TRIPWIRE.replace(b"Path(", b"Path(__file__).with_name(")
CHANGED = PYTHON.replace(b"weight", b"mass")


class Host(QWidget):
    """Drive the shell callback, optionally pausing one real reply."""

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.calls = []
        self.pause = False

    def request(self, op, payload, callback):
        self.calls.append((op, payload))
        try:
            result = self.session.request(op, **payload), None
        except StudioError as error:
            result = None, str(error)
        if self.pause:
            self.callback = callback
            self.reply = result
        else:
            callback(*result)


class Settings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Use a separate offscreen Qt process.")

    def form(self, before=PYTHON, after=CHANGED, saved=SAVED):
        root = self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory())
        ).resolve()
        self.source = root / "app.py"
        self.toml = root / "app.hug.toml"
        self.source.write_bytes(before)
        self.toml.write_bytes(saved)
        self.session = self.enterContext(
            Session(
                HUG.with_name("hug-studio" + SUFFIX),
                [
                    "--source",
                    source_argument(self.source),
                    "--function",
                    NAME,
                    "--hug",
                    str(HUG),
                    *protocol_args(),
                ],
                native=True,
            )
        )
        self.session.request("open", target=0)
        self.source.write_bytes(after)
        self.doc = self.session.request("open", target=0)
        self.assertIn("repair", self.doc)
        self.host = Host(self.session)
        self.addCleanup(self.host.hide)
        self.installed = []
        d = PresentationRepair(self.host, 0, self.doc)
        self.addCleanup(d.hide)
        d.accepted.connect(lambda: self.installed.append(d.saved))
        d.open()
        self.app.processEvents()
        self.assertFalse(d.primary.isEnabled())
        self.assertFalse(self.host.calls)
        self.assertIsNone(d.saved)
        return d

    def check(self, source=CHANGED, settings=SAVED):
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()},
            {"app.py": source, "app.hug.toml": settings},
        )

    def review(self, d):
        d.fields["weight"].setCurrentText("Use mass")
        d.order.setCurrentIndex(d.order.findData("remap"))
        self.assertTrue(d.primary.isEnabled(), d.problem.text())
        d.primary.click()
        if not self.host.pause:
            self.assertEqual(d.steps.currentIndex(), 1, d.problem.text())

    def test_keyboard_adoption_preview_back_and_explicit_save(self):
        d = self.form()
        field = d.fields["weight"]
        self.assertTrue(field.hasFocus())
        self.assertEqual(field.currentData(), "")
        self.assertEqual(d.order.currentData(), "")
        disclosure = " ".join(label.text() for label in d.findChildren(QLabel))
        for private in (
            "canary",
            "_actor",
            "Estimate",
            "Mass (kg)",
            "Include packaging",
        ):
            self.assertNotIn(private, disclosure)
        d.accept()
        self.assertEqual(self.host.calls, [])
        QTest.keyClick(field, KEY.Key_Down)
        self.assertFalse(d.primary.isEnabled())
        QTest.keyClick(field, KEY.Key_Tab)
        self.assertTrue(d.order.hasFocus())
        QTest.keyClick(d.order, KEY.Key_Down)
        QTest.keyClick(d.order, KEY.Key_Tab)
        self.assertTrue(d.primary.hasFocus())
        self.assertEqual(d.plan(), REMAP)
        QTest.keyClick(d.primary, KEY.Key_Return)
        self.assertTrue(d.back.hasFocus())
        self.assertTrue(d.diff.isReadOnly())
        self.assertIn("[calculate_shipping.fields.mass]", d.diff.toPlainText())
        self.assertNotIn("sibling-canary", d.diff.toPlainText())
        self.assertTrue(d.tabs.isTabVisible(1))
        d.tabs.setCurrentIndex(1)
        self.app.processEvents()
        self.assertIn(
            "Mass (kg)",
            " ".join(label.text() for label in d.canvas.findChildren(QLabel)),
        )
        self.check()
        QTest.keyClick(d, KEY.Key_Escape)
        self.assertEqual(d.steps.currentIndex(), 0)
        self.app.processEvents()
        self.assertTrue(field.hasFocus())
        self.assertEqual(d.plan(), REMAP)
        self.assertFalse(d.diff.toPlainText())
        self.check()
        d.primary.click()
        d.primary.click()
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(self.installed, [d.saved])
        self.assertEqual(d.saved, self.session.request("open", target=0))
        self.assertEqual(d.saved["overrides"]["order"], ["international", "mass"])
        self.assertEqual(
            [p["mode"] for _, p in self.host.calls], ["review", "review", "save"]
        )
        for op, payload in self.host.calls:
            self.assertEqual(op, "repair")
            self.assertEqual(payload["plan"], REMAP)
            self.assertEqual(payload["revision"], self.doc["revision"])
        result = tomllib.loads(self.toml.read_text())
        self.assertEqual(result[NAME]["fields"]["mass"]["label"], "Mass (kg)")
        self.assertEqual(result["sibling"], {"button": "sibling-canary"})
        self.check(settings=self.toml.read_bytes())

    def test_long_form_keeps_focused_choice_visible_after_review(self):
        old = [f"previous_shipment_weight_in_kg_{i:02}" for i in range(18)]
        new = [name.replace("previous", "current") for name in old]

        def source(names):
            arguments = ", ".join(f"{name}: str" for name in names)
            return PYTHON.replace(b"weight: float", arguments.encode())

        settings = "".join(
            f'[{NAME}.fields.{name}]\nlabel = "Package {i}"\n'
            for i, name in enumerate(old)
        ).encode()
        d = self.form(source(old), source(new), settings)
        d.resize(460, 410)
        viewport = d.steps.widget(0).viewport()

        def visible(widget):
            self.app.processEvents()
            self.assertTrue(widget.hasFocus())
            self.assertTrue(
                viewport.rect().contains(widget.mapTo(viewport, widget.rect().center()))
            )

        for before, after in zip(old, new, strict=True):
            field = d.fields[before]
            visible(field)
            field.setCurrentIndex(field.findData(after))
            QTest.keyClick(field, KEY.Key_Tab)
        self.assertTrue(d.primary.hasFocus())
        QTest.keyClick(d.primary, KEY.Key_Return)
        self.app.processEvents()
        self.assertTrue(d.back.hasFocus(), d.problem.text())
        d.tabs.setCurrentIndex(1)
        self.app.processEvents()
        self.assertIs(self.app.activeWindow(), d)
        QTest.keyClick(d.back, KEY.Key_Escape)
        visible(d.fields[old[0]])
        self.assertEqual(d.plan()["fields"], dict(zip(old, new, strict=True)))
        self.check(source(new), settings)

    def test_discard_and_reset_require_separate_choices(self):
        d = self.form()
        d.fields["weight"].setCurrentText("Discard settings")
        self.assertFalse(d.primary.isEnabled())
        d.order.setCurrentIndex(d.order.findData("remap"))
        self.assertFalse(d.primary.isEnabled())
        self.assertIn("order", d.problem.text())
        d.order.setCurrentIndex(d.order.findData("reset"))
        self.assertEqual(d.plan(), DISCARD)
        d.primary.click()
        self.assertIn('-label = "Mass (kg)"', d.diff.toPlainText())
        self.check()
        d.primary.click()
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted, d.problem.text())
        self.assertEqual(d.saved["overrides"], {"button": "Estimate"})
        self.check(
            settings=SAVED.split(b"order =")[0]
            + b"[sibling]"
            + SAVED.split(b"[sibling]")[1]
        )

    def test_caption_without_an_order_does_not_add_an_order(self):
        saved = SAVED.replace(b'order = ["international", "weight"]\n', b"")
        d = self.form(saved=saved)
        self.assertIsNone(d.order)
        d.fields["weight"].setCurrentText("Use mass")
        self.assertEqual(d.plan(), {"fields": {"weight": "mass"}})
        d.primary.click()
        self.assertEqual(d.steps.currentIndex(), 1, d.problem.text())
        self.check(settings=saved)
        d.primary.click()
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted, d.problem.text())
        changed = self.toml.read_bytes()
        self.assertEqual(
            tomllib.loads(changed.decode()),
            tomllib.loads(saved.replace(b"fields.weight", b"fields.mass").decode()),
        )
        self.assertEqual(
            changed.partition(b"[sibling]")[2], saved.partition(b"[sibling]")[2]
        )
        self.check(settings=changed)

    def test_declines_unknown_or_private_choices(self):
        d = self.form()
        d.reject()
        for change in (
            {"stale": {"weight": ["unrecognized"]}},
            {"stale": {"_actor": ["label"]}},
            {"candidates": ["missing"]},
            {"fields": ["mass", "_actor"]},
        ):
            with self.subTest(change=change):
                invalid = dict(self.doc, repair=self.doc["repair"] | change)
                blocked = PresentationRepair(self.host, 0, invalid)
                self.assertFalse(blocked.fields)
                self.assertFalse(blocked.primary.isEnabled())
                blocked.accept()
                self.assertFalse(self.host.calls)
                self.assertIsNone(blocked.saved)
        self.check()

    def test_same_name_type_change_only_removes_rows(self):
        original = PYTHON.replace(b"weight: float", b"weight: str")
        saved = SAVED.replace(b'label = "', b'rows = 8\nlabel = "')
        d = self.form(original, PYTHON, saved)
        option = d.fields["weight"]
        self.assertEqual(option.count(), 2)
        option.setCurrentText("Remove incompatible row count")
        d.order.setCurrentIndex(d.order.findData("remap"))
        self.assertEqual(d.plan(), {"fields": {"weight": None}, "order": "remap"})
        d.primary.click()
        self.assertIn("-rows = 8", d.diff.toPlainText())
        self.assertNotIn("Mass (kg)", d.diff.toPlainText())
        d.primary.click()
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.check(PYTHON, SAVED)

    def test_added_input_with_only_an_order_choice(self):
        changed = PYTHON.replace(b"weight: float", b"weight: float, zone: int")
        d = self.form(after=changed)
        self.assertEqual(d.fields, {})
        self.assertTrue(d.order.hasFocus())
        d.order.setCurrentIndex(d.order.findData("remap"))
        self.assertFalse(d.primary.isEnabled())
        d.order.setCurrentIndex(d.order.findData("reset"))
        self.assertEqual(d.plan(), {"fields": {}, "order": "reset"})
        d.primary.click()
        d.primary.click()
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.check(
            changed, SAVED.replace(b'order = ["international", "weight"]\n', b"")
        )

    def test_collisions_and_changed_choices_retire_review(self):
        changed = CHANGED.replace(b"international", b"overseas")
        d = self.form(after=changed)
        for combo in d.fields.values():
            combo.setCurrentText("Use mass")
        d.order.setCurrentIndex(d.order.findData("remap"))
        self.assertFalse(d.primary.isEnabled())
        self.assertIn("at most once", d.problem.text())
        d.fields["international"].setCurrentText("Use overseas")
        d.primary.click()
        self.assertEqual(d.steps.currentIndex(), 1, d.problem.text())
        d.fields["weight"].setCurrentText("Discard settings")
        self.assertEqual(d.steps.currentIndex(), 0)
        self.assertFalse(d.primary.isEnabled())
        self.assertEqual(len(self.host.calls), 1)
        self.check(changed)

    def test_external_toml_edit_invalidates_confirmation(self):
        d = self.form()
        self.review(d)
        changed = SAVED + b"# separate edit\n"
        self.toml.write_bytes(changed)
        d.primary.click()
        self.assertFalse(self.installed)
        self.assertTrue(d.isVisible())
        self.assertIn("changed", d.problem.text())
        self.assertEqual(d.plan(), REMAP)
        self.assertEqual(d.steps.currentIndex(), 0)
        self.check(settings=changed)

    def test_new_baseline_rejects_original_review_even_with_identical_disk_bytes(self):
        d = self.form()
        self.review(d)
        self.source.write_bytes(PYTHON)
        self.session.request("open", target=0)
        self.source.write_bytes(CHANGED)
        fresh = self.session.request("open", target=0)
        self.assertNotEqual(fresh["revision"], self.doc["revision"])
        d.primary.click()
        self.assertIsNone(d.saved)
        self.assertEqual(d.plan(), REMAP)
        self.check()

    def test_late_review_after_cancellation_is_ignored(self):
        d = self.form()
        self.host.pause = True
        self.review(d)
        self.assertFalse(d.primary.isEnabled())
        d.reject()
        self.host.callback(*self.host.reply)
        self.assertFalse(d.isVisible())
        self.assertEqual(d.result(), QDialog.DialogCode.Rejected)
        self.assertFalse(d.diff.toPlainText())
        self.assertFalse(self.installed)
        self.check()

    def test_cannot_close_or_start_second_save_while_waiting_for_reopen(self):
        d = self.form()
        self.review(d)
        self.host.pause = True
        d.primary.click()
        self.assertTrue(d.saving)
        self.assertFalse(d.primary.isEnabled())
        self.assertFalse(d.back.isEnabled())
        d.close()
        d.reject()
        d.accept()
        self.assertTrue(d.isVisible())
        self.assertEqual(len(self.host.calls), 2)
        self.assertFalse(self.installed)
        self.host.callback(*self.host.reply)
        self.assertEqual(self.installed, [d.saved])
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)

    def test_malformed_review_and_wrong_reopen_do_not_signal_success(self):
        d = self.form()
        self.host.pause = True
        self.review(d)
        review = deepcopy(self.host.reply[0])
        review["form"]["name"] = "sibling"
        self.host.callback(review, None)
        self.assertEqual(d.steps.currentIndex(), 0)
        self.assertFalse(d.diff.toPlainText())
        self.check()
        d.primary.click()
        self.host.callback(*self.host.reply)
        d.primary.click()
        saved = deepcopy(self.host.reply[0])
        saved["overrides"] = {}
        self.host.callback(saved, None)
        self.assertFalse(self.installed)
        self.assertIsNone(d.saved)
        self.assertIn("disk", d.problem.text())

    def test_diff_only_review_and_reopening_an_older_editor(self):
        d = self.form()
        self.host.pause = True
        self.review(d)
        review = deepcopy(self.host.reply[0])
        review.pop("form", None)
        self.host.callback(review, None)
        self.assertFalse(d.tabs.isTabVisible(1))
        self.assertIn("mass", d.diff.toPlainText())
        d.primary.click()
        self.host.callback(*self.host.reply)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(d.saved["name"], NAME)


if __name__ == "__main__":
    unittest.main()

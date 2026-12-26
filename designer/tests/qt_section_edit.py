"""Native edits to one reusable display string, with real Rust review."""

import os
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel

from hug_studio.section_edit import SectionEditDialog, can_edit
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_form_section_runtime as form
import test_table_section_scope_runtime as table
from test_actor_runtime import AUTH
from test_runtime import HUG, SUFFIX, protocol_args, source_argument

KEY = Qt.Key
DISPLAY = b'''from pathlib import Path
import hug
from auth import identify

Path(__file__).with_name("imported").touch()


def notice(*, title: str, hours: str):
    """Developer-only instructions.
    Designer: Explain where to collect items.
    Designer.hours: Use local time.
    Designer._actor: Never expose this.
    """
    return hug.column(
        hug.heading(title),
        hug.text(hours),
        hug.row(hug.text("Bring ID."), hug.heading("Pickup")),
    )


def footer():
    return hug.text("See the desk.")


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Welcome"),
        notice(title="Front desk", hours="Monday"),
        footer(),
    )
'''
OTHER = b"""

@hug.page("/staff", provide={"_actor": identify})
def staff(*, _actor):
    return hug.row(
        notice(title="Staff desk", hours="Saturday"),
        footer(),
    )
"""


class SectionEdit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Use a separate offscreen Qt process.")

    def project(self, source=DISPLAY + OTHER, *, narrow=False, **extra):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.before = {
            "app.py": source,
            "auth.py": AUTH,
            **{k + ".py": v for k, v in extra.items()},
        }
        for name, data in self.before.items():
            (self.root / name).write_bytes(data)
        self.addCleanup(self.unchanged)
        scope = (
            ["--source", source_argument(self.root / "app.py"), "--function", "home"]
            if narrow
            else ["--project", str(self.root)]
        )
        self.session = self.enterContext(
            Session(
                HUG.with_name("hug-studio" + SUFFIX),
                [*scope, "--hug", str(HUG), *protocol_args()],
                native=True,
            )
        )
        self.targets = self.session.request("project")["targets"]

    def unchanged(self):
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()}, self.before
        )

    def dialog(self, name="home", key="0.1"):
        self.index = next(i for i, t in enumerate(self.targets) if t["name"] == name)
        self.doc = self.session.request("open", target=self.index)
        d = SectionEditDialog(None, self.doc, key)
        self.addCleanup(d.close)
        d.open()
        self.app.processEvents()
        self.assertFalse(d.review.isEnabled())
        return d

    def review(self, d):
        self.assertTrue(d.review.isEnabled(), d.problem.text())
        return self.session.request(
            "manage",
            target=self.index,
            revision=self.doc["revision"],
            operation=d.operation(),
            mode="review",
        )

    def test_local_argument_keyboard_reset_and_only_opted_in_help(self):
        self.project()
        d = self.dialog()
        self.assertTrue(can_edit(self.doc, "0.1"))
        self.assertTrue(d.choice.hasFocus())
        self.assertEqual(d.choice.count(), 4)
        self.assertIn("This use", d.choice.currentText())
        self.assertIn("Explain where to collect", d.summary.text())
        visible = " ".join(label.text() for label in d.findChildren(QLabel))
        for private in ("Developer-only", "Never expose", "Staff desk"):
            self.assertNotIn(private, visible)
        self.assertFalse(d.parameterize.isVisible())
        d.text.setPlainText("  ")
        self.assertIn("heading", d.problem.text())
        self.assertFalse(d.choice.isEnabled())
        d.accept()
        self.assertTrue(d.isVisible())
        d.reset.click()
        self.assertTrue(d.choice.isEnabled())
        self.assertEqual(d.text.toPlainText(), "Front desk")
        d.choice.setFocus()
        QTest.keyClick(d.choice, KEY.Key_Down)
        self.assertEqual(d.text.accessibleDescription(), "Use local time.")
        QTest.keyClick(d.choice, KEY.Key_Tab)
        self.assertTrue(d.text.hasFocus())
        d.text.selectAll()
        QTest.keyClicks(d.text, "Tuesday")
        QTest.keyClick(d.text, KEY.Key_Return)
        d.text.insertPlainText("9\u00a0am")
        QTest.keyClick(d.text, KEY.Key_Tab)
        self.assertTrue(d.reset.hasFocus())
        QTest.keyClick(d.reset, KEY.Key_Tab)
        self.assertTrue(d.review.hasFocus())
        QTest.keyClick(d.review, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(
            d.operation(),
            {
                "kind": "set_section_argument",
                "path": [1],
                "parameter": "hours",
                "value": "Tuesday\n9\u00a0am",
            },
        )
        review = self.review(d)
        self.assertIn('hours="Tuesday\\n9\u00a0am"', review["diff"])
        self.assertNotIn("Saturday", review["diff"])
        self.assertEqual(review["affected"], [])

    def test_definition_path_diff_and_both_audiences(self):
        self.project()
        d = self.dialog("staff", "0.0")
        self.assertIn("identify from auth.py", d.summary.text())
        d.choice.setCurrentIndex(2)
        self.assertIn("Every use", d.choice.currentText())
        self.assertIn("home", d.scope.text())
        self.assertIn("staff (guarded)", d.scope.text())
        self.assertEqual(d.text.toPlainText(), "Bring ID.")
        for invalid in ("x\x00y", "é" * 32769):
            d.text.setPlainText(invalid)
            self.assertFalse(d.review.isEnabled())
            with self.assertRaises(ValueError):
                d.operation()
        d.text.setPlainText("Bring a pass.")
        self.assertFalse(d.parameterize.isEnabled())
        self.assertEqual(
            d.operation(),
            {
                "kind": "set_section_text",
                "section": "notice",
                "path": [2, 0],
                "value": "Bring a pass.",
            },
        )
        review = self.review(d)
        self.assertIn('hug.text("Bring a pass.")', review["diff"])
        self.assertNotIn("Staff desk", review["diff"])
        self.assertEqual([p["name"] for p in review["affected"]], ["home"])
        self.assertIn("provider auth.py / identify", str(review["review"]))
        self.assertIn("no provider", str(review["review"]))
        self.before["auth.py"] += b"# policy changed\n"
        (self.root / "auth.py").write_bytes(self.before["auth.py"])
        with self.assertRaises(StudioError):
            self.review(d)
        self.assertEqual(d.text.toPlainText(), "Bring a pass.")

    def test_parameterize_requires_new_name_and_keeps_each_call(self):
        self.project()
        d = self.dialog()
        d.choice.setCurrentIndex(3)
        self.assertTrue(d.parameterize.isVisible())
        QTest.keyClick(d.parameterize, KEY.Key_Space)
        self.assertTrue(d.parameter.hasFocus())
        self.assertTrue(d.text.isReadOnly())
        self.assertFalse(d.choice.isEnabled())
        self.assertIn("required keyword-only", d.scope.text())
        for invalid in ("", "class", "_actor", "notice", "title", "hug", "x" * 129):
            d.parameter.setText(invalid)
            self.assertFalse(d.review.isEnabled())
        d.parameter.setText("password")
        with self.assertRaises(StudioError):
            self.review(d)
        d.parameter.setText("label")
        self.assertEqual(
            d.operation(),
            {
                "kind": "parameterize_section",
                "section": "notice",
                "path": [2, 1],
                "parameter": "label",
            },
        )
        review = self.review(d)
        self.assertIn("hours: str, label: str", review["diff"])
        self.assertIn("hug.heading(label)", review["diff"])
        self.assertEqual(review["diff"].count('label="Pickup"'), 2)
        self.assertEqual([p["name"] for p in review["affected"]], ["staff"])
        d.reset.click()
        self.assertFalse(d.review.isEnabled())
        self.assertTrue(d.choice.isEnabled())
        self.assertFalse(d.text.isReadOnly())
        self.assertFalse(d.parameter.isVisible())

    def test_root_literal_unknown_caller_and_partial_catalog(self):
        self.project(DISPLAY)
        d = self.dialog(key="0.2")
        d.parameterize.click()
        d.parameter.setText("instruction")
        self.assertEqual(d.operation()["path"], [])
        self.assertIn("def footer(*, instruction: str)", self.review(d)["diff"])
        d.reject()
        # The editor's unrefreshed selection cannot see a newly added caller.
        self.before["app.py"] += OTHER
        (self.root / "app.py").write_bytes(self.before["app.py"])
        blocked = self.dialog(key="0.2")
        self.assertFalse(can_edit(self.doc, "0.2"))
        with self.assertRaises(ValueError):
            blocked.operation()
        blocked.reject()
        local = self.dialog()
        self.assertIn("outside this selection", local.summary.text())
        self.assertEqual(local.choice.count(), 2)
        self.assertFalse(local.parameterize.isVisible())
        self.assertNotIn("staff", local.review.accessibleDescription())
        local.text.setPlainText("Main desk")
        self.assertIn("Main desk", self.review(local)["diff"])

    def test_unknown_external_caller_blocks_definition_changes(self):
        self.project(indirect=b"from app import notice\n")
        d = self.dialog()
        d.choice.setCurrentIndex(2)
        d.text.setPlainText("Bring your pass.")
        with self.assertRaisesRegex(StudioError, "indirect.py"):
            self.review(d)
        self.assertEqual(d.text.toPlainText(), "Bring your pass.")
        d.reset.click()
        d.parameterize.click()
        d.parameter.setText("instruction")
        with self.assertRaisesRegex(StudioError, "indirect.py"):
            self.review(d)
        self.assertEqual(d.parameter.text(), "instruction")

    def test_narrow_and_missing_or_stale_placements(self):
        self.project(narrow=True)
        d = self.dialog()
        self.assertFalse(can_edit(self.doc, "0.1"))
        self.assertFalse(d.choice.isEnabled())
        d.accept()
        self.assertTrue(d.isVisible())
        with self.assertRaises(ValueError):
            d.operation()
        QTest.keyClick(d, KEY.Key_Escape)
        with self.assertRaises(StudioError):
            self.session.request(
                "manage",
                target=self.index,
                revision=self.doc["revision"],
                mode="review",
                operation={
                    "kind": "set_section_argument",
                    "path": [1],
                    "parameter": "title",
                    "value": "Other",
                },
            )

    def test_guarded_writer_only_allows_selected_call(self):
        self.project(form.PLACED, notes=form.WRITER)
        d = self.dialog("desk")
        self.assertEqual(d.choice.count(), 1)
        self.assertFalse(d.parameterize.isVisible())
        for part in (
            "save_note",
            "item, note",
            "current account as _actor",
            "on submission",
        ):
            self.assertIn(part, d.summary.text())
        self.assertNotIn("notes.jsonl", d.summary.text())
        d.text.setPlainText(form.UPDATED_TITLE)
        self.assertEqual(d.operation(), form.EDIT)
        diff = self.review(d)["diff"]
        self.assertIn('title="Tool care"', diff)
        self.assertNotIn("Return notes", diff)
        self.assertNotIn("save_note", diff)
        for change in (
            {"controls": []},
            {"actor": None},
            {"site_error": "ambiguous"},
            {"revision": ""},
        ):
            self.assertFalse(can_edit(self.doc | change, "0.1"))

    def test_guarded_nested_reader_and_inconsistent_evidence(self):
        self.project(table.PLACED, stockroom=table.STOCK)
        d = self.dialog("desk", "0.0.1")
        self.assertEqual(d.choice.count(), 1)
        self.assertIn('["area, zone", "category"]', d.summary.text())
        self.assertIn("on page load and refresh", d.summary.text())
        d.text.setPlainText("Repairs")
        self.assertEqual(d.operation(), table.EDIT)
        self.assertIn('inventory(title="Repairs")', self.review(d)["diff"])
        for key in ("0", "0.0", "0.0.0", "0.1.0", "0.1.1", "0.-1"):
            self.assertFalse(can_edit(self.doc, key))
        for field in ("section", "arg.title"):
            stale = deepcopy(self.doc)
            del stale["page"]["root"]["children"][0]["children"][1]["properties"][field]
            self.assertFalse(can_edit(stale, "0.0.1"))
        bad = deepcopy(self.doc)
        bad["sections"][0]["uses"][0]["path"] = [1]
        self.assertFalse(can_edit(bad, "0.0.1"))


if __name__ == "__main__":
    unittest.main()

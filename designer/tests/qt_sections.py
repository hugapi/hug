"""Exercise reusable section placement against an installed, isolated native pipe."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel

from hug_studio.sections import SectionDialog, can_place
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_form_section_runtime as form
import test_table_section_scope_runtime as table
from qt_create import BIN, CLI, SUFFIX
from test_actor_runtime import AUTH
from test_runtime import protocol_args, source_argument

KEY = Qt.Key
DISPLAY = b'''import hug


def notice(*, title: str, hours: str):
    """Developer-only instructions.

    Designer: Explain where to collect items.
    Designer.hours: Use local time.
    Designer._actor: Never expose this.
    """
    return hug.column(
        hug.heading(title, level=2),
        hug.text(hours),
    )


def footer():
    """Private summary.
    Designer: Duplicate help must remain hidden.
    Designer: Another hidden value.
    """
    return hug.text("Ask at the desk.")


def computed():
    raise AssertionError("unknown helper")


@hug.page("/")
def home():
    return hug.column(hug.heading("Welcome"), notice(title="Front desk", hours="Monday"))


@hug.page("/hours")
def visit():
    return hug.row(
        hug.column(hug.heading("Open hours"), hug.text("Drop box")),
        hug.text("Map"),
    )


@hug.page("/address")
def address():
    return hug.text("Contact the library.")
'''


class Sections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def project(self, source, *, narrow=None, **files):
        root = self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory())
        ).resolve()
        self.before = {
            "app.py": source,
            **{f"{name}.py": value for name, value in files.items()},
        }
        for name, value in self.before.items():
            (root / name).write_bytes(value)
        self.addCleanup(self.unchanged)
        args = (
            ["--source", source_argument(root / "app.py"), "--function", narrow]
            if narrow
            else ["--project", str(root)]
        )
        self.session = self.enterContext(
            Session(
                BIN / ("hug-studio" + SUFFIX),
                [*args, "--hug", str(CLI), *protocol_args()],
                native=True,
            )
        )
        self.targets = self.session.request("project")["targets"]

    def unchanged(self):
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()}, self.before
        )

    def dialog(self, page, key="0"):
        self.index = next(i for i, t in enumerate(self.targets) if t["name"] == page)
        self.doc = self.session.request("open", target=self.index)
        d = SectionDialog(None, self.doc, key)
        self.addCleanup(d.close)
        d.show()
        self.app.processEvents()
        self.assertFalse(d.review.isEnabled())
        return d

    def review(self, d):
        self.assertTrue(d.review.isEnabled(), d.problem.text())
        return self.session.request(
            "manage",
            mode="review",
            operation=d.operation(),
            target=self.index,
            revision=self.doc["revision"],
        )

    def test_keyboard_placement_and_only_opted_in_help(self):
        self.project(DISPLAY)
        d = self.dialog("visit", "0.0.0")
        self.assertTrue(can_place(self.doc, "0.0.0"))
        self.assertFalse(d.section.isEditable())
        self.assertEqual(d.section.count(), 3)
        self.assertEqual(d.section.findData("computed"), -1)
        self.assertTrue(d.section.hasFocus())
        QTest.keyClick(d.section, KEY.Key_Down)
        self.app.processEvents()  # Qt posts show events for newly added inputs.
        self.assertEqual(d.section.currentData(), "notice")
        self.assertIn("Explain where to collect items.", d.summary.text())
        self.assertIn("Visible uses · home", d.review.accessibleDescription())
        self.assertEqual(d.inputs["hours"].accessibleDescription(), "Use local time.")
        self.assertIn("required", d.inputs["title"].accessibleName())
        self.assertNotIn("Developer-only", json.dumps(self.doc))
        self.assertNotIn("Never expose this", json.dumps(self.doc))
        for field in (d.section, d.group, d.position):
            self.assertTrue(field.hasFocus())
            QTest.keyClick(field, KEY.Key_Tab)
        title = d.inputs["title"]
        self.assertTrue(title.hasFocus())
        QTest.keyClicks(title, "  ")
        d.accept()
        self.assertTrue(d.isVisible())
        self.assertFalse(d.review.isEnabled())
        title.selectAll()
        QTest.keyClicks(title, "East entrance")
        self.assertTrue(d.review.isEnabled())
        self.assertEqual(d.operation()["arguments"]["hours"], "")
        QTest.keyClick(title, KEY.Key_Tab)
        hours = d.inputs["hours"]
        self.assertTrue(hours.hasFocus())
        QTest.keyClicks(hours, "Saturday")
        QTest.keyClick(hours, KEY.Key_Return)
        QTest.keyClicks(hours, "9 am to noon")
        QTest.keyClick(hours, KEY.Key_Tab)
        self.assertTrue(d.review.hasFocus())
        QTest.keyClick(d.review, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(
            d.operation(),
            {
                "kind": "insert_section",
                "parent": [0],
                "index": 1,
                "section": "notice",
                "arguments": {
                    "title": "East entrance",
                    "hours": "Saturday\n9 am to noon",
                },
            },
        )
        review = self.review(d)
        self.assertIn(
            'notice(title="East entrance", hours="Saturday\\n9 am to noon")',
            review["diff"],
        )
        self.assertNotIn("Use local time", json.dumps(review))

    def test_existing_shared_page_and_switching_helpers(self):
        self.project(DISPLAY)
        d = self.dialog("home", "0.1")
        self.assertTrue(self.doc.get("shared"))
        d.section.setCurrentIndex(d.section.findData("notice"))
        d.inputs["title"].setPlainText("New heading")
        d.inputs["hours"].setPlainText("x" * 65537)
        self.assertFalse(d.review.isEnabled())
        d.section.setCurrentIndex(d.section.findData("footer"))
        self.assertEqual(d.operation()["arguments"], {})
        self.assertNotIn("Private summary", json.dumps(self.doc))
        self.assertNotIn("Duplicate help", json.dumps(self.doc))
        self.assertNotIn(
            "Use local time", "".join(label.text() for label in d.findChildren(QLabel))
        )
        self.assertNotIn("Explain where to collect", d.review.accessibleDescription())
        self.assertEqual(d.operation()["index"], 2)
        self.assertIn("footer()", self.review(d)["diff"])
        d.section.setCurrentIndex(d.section.findData("notice"))
        self.assertEqual(d.inputs["title"].toPlainText(), "")
        self.assertFalse(d.review.isEnabled())
        QTest.keyClick(d, KEY.Key_Escape)
        self.assertEqual(d.result(), QDialog.DialogCode.Rejected)

    def test_guarded_writer_disclosure_and_exact_binding(self):
        self.project(form.APP, auth=AUTH, notes=form.WRITER)
        public = self.dialog("visitors")
        self.assertFalse(can_place(self.doc, "0"))
        self.assertFalse(public.section.isEnabled())
        with self.assertRaises(ValueError):
            public.operation()
        d = self.dialog("desk", "0.0")
        d.section.setCurrentIndex(d.section.findData("note_form"))
        for detail in (
            "identify from auth.py",
            "save_note",
            "notes.py:5",
            "item, note",
            "Form key · note",
            "Save & continue",
            "Clear on success · note",
            "Focus on success · note",
            "current account as _actor",
            "on submission",
            "Visible uses · returns",
        ):
            self.assertIn(detail, d.summary.text())
        self.assertNotIn("notes.jsonl", json.dumps(self.doc))
        d.inputs["title"].setPlainText(form.TITLE)
        self.assertEqual(d.operation(), form.INSERT)
        review = self.review(d)
        self.assertIn("loans.note", " ".join(review["review"]))
        self.assertIn('note_form(title="Tools & repairs")', review["diff"])
        self.before["auth.py"] += b"# provider changed\n"
        (self.root / "auth.py").write_bytes(self.before["auth.py"])
        with self.assertRaises(StudioError):
            self.review(d)

    def test_guarded_reader_nested_key_scope_and_public_exclusion(self):
        self.project(table.APP, auth=AUTH, stockroom=table.STOCK)
        self.assertFalse(self.dialog("home").section.isEnabled())
        d = self.dialog("desk", "0.0")
        d.section.setCurrentIndex(d.section.findData("inventory"))
        d.inputs["title"].setPlainText("Returns")
        self.assertEqual(d.operation(), table.INSERT)
        for detail in (
            '["area, zone", "category"]',
            "stockroom.py:6",
            "list_items",
            "Filters · category",
            "Table key · stock",
            "on page load and refresh",
            "current account as _actor",
        ):
            self.assertIn(detail, d.review.accessibleDescription())
        self.assertIn("desk.stock", " ".join(self.review(d)["review"]))
        d.group.setCurrentIndex(d.group.findData("0.1"))
        with self.assertRaises(StudioError):
            self.review(d)

    def test_public_reader_receives_no_account(self):
        self.project(
            table.APP, auth=AUTH, stockroom=table.STOCK.replace(b"_actor, ", b"")
        )
        d = self.dialog("home")
        d.section.setCurrentIndex(d.section.findData("inventory"))
        d.inputs["title"].setPlainText("Inventory")
        self.assertIn("No access provider", d.summary.text())
        self.assertIn("reader receives no account", d.summary.text())
        self.assertIn("reader receives no account", " ".join(self.review(d)["review"]))

    def test_single_page_scope_cannot_activate_helpers(self):
        self.project(DISPLAY, narrow="visit")
        d = self.dialog("visit")
        self.assertFalse(can_place(self.doc, "0"))
        self.assertFalse(d.section.isEnabled())
        self.assertFalse(self.doc.get("sections"))
        d.accept()
        self.assertTrue(d.isVisible())

    def test_only_nonempty_editable_groups_offer_placement(self):
        self.project(DISPLAY)
        self.assertFalse(self.dialog("address").section.isEnabled())
        self.dialog("visit")
        self.assertFalse(can_place(self.doc, "0.4"))
        for extra in (
            {"readonly": "computed"},
            {"site_repair": ["/gone"]},
            {"repair": True},
            {"page": {"root": {"kind": "row", "children": []}}},
            {"page": {"root": {"kind": "row", "children": [{"kind": "opaque"}]}}},
        ):
            self.assertFalse(can_place(self.doc | extra, "0"))


if __name__ == "__main__":
    unittest.main()

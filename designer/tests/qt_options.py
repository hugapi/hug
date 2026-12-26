"""Exercise saved-page option dialogs against the installed editor, without saving."""

import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from hug_studio.options import options_for
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import CHOICE_SOURCE

KEY = Qt.Key
BIN = Path(sysconfig.get_path("scripts"))
SUFFIX = ".exe" if os.name == "nt" else ""
CLI = BIN / ("hug" + SUFFIX)
AUTH = b"""def identify(request) -> str:
    raise PermissionError
"""
GUARDED = b"""from pathlib import Path
import hug
from auth import identify
Path(__file__).with_name("imported").touch()

def save(topic: str, text: str, *, _actor: str) -> str:
    raise AssertionError("no writes")

def notes(*, _actor: str):
    raise AssertionError("no reads")

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    first = hug.form(save, key="first", clear_on_success=["text", "topic"], focus_on_success="topic")
    last = hug.form(save, key="last")
    return hug.column(
        first, hug.row(last, hug.table(
            notes, columns=["topic", "text"], page_size=8,
            refresh_every=30, refresh_on=first.success,
        )),
    )
"""
PUBLIC = b"""import hug
from dataclasses import dataclass

@dataclass
class Parcel:
    weight: int

def send(parcel: Parcel, note: str):
    raise AssertionError("no writes")

def shipments():
    raise AssertionError("no reads")

@hug.page("/")
def home():
    return hug.column(hug.form(send), hug.table(shipments, columns=["note"]))
"""


class Options(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Use a separate offscreen Qt process.")
        cls.tag = subprocess.check_output(
            [CLI, "--protocol"], text=True, timeout=5
        ).strip()

    def project(self, source=GUARDED):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Qt options "))
        )
        self.files = {"app.py": source}
        if b"from auth" in source:
            self.files["auth.py"] = AUTH
        for name, data in self.files.items():
            (self.root / name).write_bytes(data)
        self.addCleanup(self.unchanged)
        args = [
            "--project",
            str(self.root.resolve()),
            "--hug",
            str(CLI),
            "--hug-protocol",
            self.tag,
        ]
        self.session = self.enterContext(
            Session(BIN / ("hug-studio" + SUFFIX), args, native=True)
        )
        targets = self.session.request("project")["targets"]
        self.target = next(i for i, t in enumerate(targets) if t["name"] == "home")
        self.doc = self.session.request("open", target=self.target)

    def unchanged(self):
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()}, self.files
        )

    def dialog(self, key):
        d = options_for(None, self.doc, key)
        self.assertIsNotNone(d)
        self.addCleanup(d.close)
        d.open()
        self.app.processEvents()
        self.assertFalse(d.review.isEnabled())
        if "auth.py" in self.files:
            self.assertIn("identify", d.summary.text())
            self.assertIn("auth.py", d.summary.text())
        return d

    def review(self, operation):
        result = self.session.request(
            "manage",
            target=self.target,
            revision=self.doc["revision"],
            operation=operation,
            mode="review",
        )
        self.assertTrue(result["digest"])
        if "auth.py" in self.files:
            self.assertIn("identify", str(result["review"]))
        return result["diff"]

    def test_boolean_samples_and_literal_values_on_a_standalone_form(self):
        from PySide6.QtWidgets import QComboBox

        from hug_studio.canvas import Canvas

        self.project(CHOICE_SOURCE)
        canvas = Canvas()
        self.addCleanup(canvas.close)
        self.assertNotIn("PRIVATE_SENTINEL", str(self.doc))
        canvas.show_model(self.doc, {}, self.doc, "agree")
        for name in ("agree", "other", "flag"):
            choice = canvas.findChild(QComboBox, name)
            self.assertFalse(choice.isEnabled())
            self.assertEqual(choice.currentData(), "false", name)
            self.assertEqual(choice.currentText(), "false" if name == "flag" else "No")

    def test_typed_inputs_and_selected_filters_are_inert(self):
        from PySide6.QtWidgets import QCheckBox, QComboBox, QPushButton, QTableWidget

        from hug_studio.canvas import Canvas

        self.project(b"""import hug
from typing import Literal
from pathlib import Path

Path(__file__).with_name("imported").touch()

def reserve(name: str, agree: bool, other: bool | None, flag_label: Literal["true", "false"]="false", size: Literal["S", "M", "L"]="M", notify: bool=False, note: str="hidden-default"):
    raise AssertionError("writer")

def stock(*, category: Literal["All", "Books"]="Books", mode: Literal["All", "New"]="All"):
    raise AssertionError("reader")

@hug.page("/")
def home():
    return hug.column(
        hug.form(reserve),
        hug.table(stock, columns=["title"], filters=["category"]),
    )
""")
        canvas = Canvas()
        self.addCleanup(canvas.close)
        for data in (
            self.doc,
            self.session.request(
                "manage",
                target=self.target,
                revision=self.doc["revision"],
                mode="review",
                operation={"kind": "route", "route": "/library"},
            ),
        ):
            self.assertNotIn("hidden-default", str(data["page"]))
            self.assertNotIn("mode", str(data["page"]))
            canvas.show_model(data, {}, data, "0")
            self.assertEqual(canvas.findChild(QComboBox, "size").currentText(), "M")
            self.assertIsNotNone(canvas.findChild(QCheckBox, "notify"))
            self.assertEqual(
                canvas.findChild(QComboBox, "filter.0.1.category").currentText(),
                "Books",
            )
            for name in ("agree", "other", "flag_label"):
                choice = canvas.findChild(QComboBox, name)
                self.assertEqual(choice.currentData(), "false", name)
                self.assertEqual(
                    choice.currentText(), "false" if name == "flag_label" else "No"
                )
            self.assertEqual(len(canvas.findChildren(QComboBox)), 5)
            self.assertEqual(canvas.findChild(QTableWidget).rowCount(), 0)
            for widget in (
                canvas.findChildren(QPushButton)
                + canvas.findChildren(QComboBox)
                + canvas.findChildren(QCheckBox)
            ):
                if widget.objectName() != "canvasLayer":
                    self.assertFalse(widget.isEnabled(), widget.objectName())

    def test_guarded_success_preserves_order_placement_and_keyboard_focus(self):
        self.project()
        d = self.dialog("0.0")
        self.assertIn("first", d.summary.text())
        self.assertEqual(d.clear.count(), 2)
        self.assertTrue(d.clear.hasFocus())
        QTest.keyClick(d.clear, KEY.Key_Tab)
        self.assertTrue(d.focus.hasFocus())
        QTest.keyClick(d.focus, KEY.Key_Up)
        self.assertTrue(d.review.isEnabled())
        self.assertEqual(
            d.operation(),
            {
                "kind": "set_form_success",
                "path": [0],
                "clear_on_success": ["text", "topic"],
                "focus_on_success": None,
            },
        )
        diff = self.review(d.operation())
        self.assertIn(
            '+    first = hug.form(save, key="first", clear_on_success=["text", "topic"])',
            diff,
        )
        self.assertNotIn("last", diff)
        QTest.keyClick(d.focus, KEY.Key_Down)
        self.assertFalse(d.review.isEnabled())
        QTest.keyClick(d.focus, KEY.Key_Backtab)
        QTest.keyClick(d.clear, KEY.Key_Space)
        QTest.keyClick(d.clear, KEY.Key_Down)
        QTest.keyClick(d.clear, KEY.Key_Space)
        self.assertEqual(d.operation()["clear_on_success"], [])
        QTest.keyClick(d.clear, KEY.Key_Tab)
        QTest.keyClick(d.focus, KEY.Key_Tab)
        self.assertTrue(d.review.hasFocus())
        QTest.keyClick(d.review, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertIn(
            '+    first = hug.form(save, key="first", focus_on_success="topic")',
            self.review(d.operation()),
        )

    def test_table_permutation_and_unsigned_polling_limits(self):
        self.project()
        d = self.dialog("0.1.1")
        self.assertEqual(d.connection.currentText(), "first.success")
        self.assertFalse(d.up.isEnabled())
        self.assertEqual(d.rows.text(), "8")
        self.assertEqual(d.seconds.text(), "30")
        QTest.keyClick(d.down, KEY.Key_Space)
        self.assertTrue(d.columns.hasFocus())
        self.assertFalse(d.down.isEnabled())
        self.assertFalse(d.connection.isEnabled())
        for value in ("", "-1", "0", "101", "1.0", "1e2"):
            d.rows.setText(value)
            self.assertFalse(d.review.isEnabled())
            self.assertIn("100", d.problem.text())
        d.rows.setText("100")
        for value in ("", "0", "-1", "1.4", "4294967296", "9" * 4500):
            d.seconds.setText(value)
            self.assertFalse(d.review.isEnabled())
            self.assertIn("seconds", d.problem.text())
        d.seconds.setText("4294967295")
        self.assertTrue(d.review.isEnabled())
        self.assertEqual(
            d.operation(),
            {
                "kind": "set_table_options",
                "path": [1, 1],
                "columns": ["text", "topic"],
                "page_size": 100,
                "refresh_every": 4294967295,
            },
        )
        diff = self.review(d.operation())
        self.assertIn('columns=["text", "topic"], page_size=100', diff)
        self.assertIn("refresh_every=4294967295, refresh_on=first.success", diff)
        d.polling.click()
        self.assertFalse(d.seconds.isEnabled())
        self.assertIsNone(d.operation()["refresh_every"])
        self.assertRegex(self.review(d.operation()), r"\+ +refresh_on=first\.success,")
        d.polling.click()
        self.assertTrue(d.seconds.hasFocus())
        self.assertEqual(d.seconds.text(), "4294967295")
        d.seconds.setText("30")
        d.rows.setText("8")
        d.up.click()
        self.assertFalse(d.review.isEnabled())
        self.assertTrue(d.connection.isEnabled())

    def test_only_named_forms_connect_change_and_disconnect(self):
        self.project()
        d = self.dialog("0.1.1")
        self.assertIn("permissions", d.notice.text())
        self.assertEqual(
            [d.connection.itemData(i) for i in range(d.connection.count())],
            [None, "first", "last"],
        )
        d.connection.setCurrentIndex(2)
        self.assertTrue(d.review.isEnabled())
        self.assertFalse(d.columns.isEnabled())
        self.assertFalse(d.rows.isEnabled())
        self.assertEqual(
            d.operation(), {"kind": "connect", "path": [1, 1], "binding": "last"}
        )
        self.assertIn(
            "+            refresh_every=30, refresh_on=last.success,",
            self.review(d.operation()),
        )
        d.connection.setCurrentIndex(1)
        self.assertTrue(d.columns.isEnabled())
        self.assertFalse(d.review.isEnabled())
        d.connection.setCurrentIndex(0)
        self.assertIsNone(d.operation()["binding"])
        self.assertIn("+            refresh_every=30,", self.review(d.operation()))

    def test_stale_provider_and_wrong_input_refused_without_losing_selection(self):
        self.project()
        d = self.dialog("0.1.0")
        d.focus.setCurrentText("text")
        wanted = d.operation()
        self.assertIn('focus_on_success="text"', self.review(wanted))
        with self.assertRaises(StudioError):
            self.review(wanted | {"focus_on_success": "_actor"})
        self.files["auth.py"] += b"# policy changed\n"
        (self.root / "auth.py").write_bytes(self.files["auth.py"])
        with self.assertRaises(StudioError):
            self.review(wanted)
        self.assertEqual(d.operation(), wanted)
        self.assertTrue(d.review.isEnabled())

    def test_record_inputs_and_public_table_defaults(self):
        self.project(PUBLIC)
        d = self.dialog("0.0")
        self.assertEqual(
            [d.focus.itemData(i) for i in range(d.focus.count())],
            [None, "parcel.weight", "note"],
        )
        QTest.keyClick(d.clear, KEY.Key_Space)
        d.focus.setCurrentIndex(1)
        diff = self.review(d.operation())
        self.assertIn('clear_on_success=["parcel.weight"]', diff)
        self.assertIn('focus_on_success="parcel.weight"', diff)
        QTest.keyClick(d.focus, KEY.Key_Escape)
        self.assertEqual(d.result(), QDialog.DialogCode.Rejected)
        table = self.dialog("0.1")
        self.assertEqual(table.rows.text(), "20")
        self.assertFalse(table.polling.isChecked())
        self.assertFalse(table.connection.isVisible())
        self.assertFalse(table.down.isEnabled())
        table.polling.click()
        self.assertFalse(table.review.isEnabled())
        table.seconds.setText("1")
        self.assertIn("refresh_every=1", self.review(table.operation()))

    def test_public_form_and_table_beside_shared_display(self):
        self.project(
            PUBLIC.split(b"@hug.page")[0]
            + b"""def notice(*, title: str):
    return hug.heading(title)

@hug.page("/")
def home():
    draft = hug.form(send)
    return hug.column(
        notice(title="Pickup"),
        draft,
        hug.table(shipments, columns=["note"], page_size=3,
                  refresh_on=draft.success, refresh_every=30),
    )
"""
        )
        self.assertTrue(self.doc["shared"])
        self.assertIsNone(options_for(None, self.doc, "0.0"))
        d = self.dialog("0.1")
        d.focus.setCurrentText("note")
        self.assertIn('focus_on_success="note"', self.review(d.operation()))
        d.reject()
        table = self.dialog("0.2")
        self.assertEqual(table.connection.currentText(), "draft.success")
        self.assertEqual(table.seconds.text(), "30")
        table.rows.setText("2")
        diff = self.review(table.operation())
        self.assertIn("page_size=2", diff)
        self.assertNotIn("notice", diff)
        guarded = self.doc["site_routes"][0] | {"guarded": True}
        for change in (
            {"edit_display": False},
            {"site_routes": []},
            {"site_routes": [guarded]},
        ):
            self.assertIsNone(options_for(None, self.doc | change, "0.2"))

    def test_no_guessing_on_unresolved_fields_or_unsupported_placements(self):
        self.project()
        for key in ("0", "0.1", "0.99", "0.-1", "0.01", "other"):
            self.assertIsNone(options_for(None, self.doc, key))
        self.assertIsNone(options_for(None, {}, "0.0"))
        for doc in (
            {"shared": True},
            {"site_repair": True},
            {"actor": None},
            {"success_inputs": {"0.0": ["text"]}},
        ):
            self.assertIsNone(options_for(None, self.doc | doc, "0.0"))

    def test_root_placement_and_unresolved_saved_group(self):
        self.project(
            PUBLIC.replace(
                b'hug.column(hug.form(send), hug.table(shipments, columns=["note"]))',
                b"hug.form(send)",
            )
        )
        d = self.dialog("0")
        d.focus.setCurrentText("note")
        self.assertEqual(d.operation()["path"], [])
        self.assertIn('focus_on_success="note"', self.review(d.operation()))
        self.files["app.py"] = self.files["app.py"].replace(
            b"form(send)", b'form(send, focus_on_success="parcel")'
        )
        (self.root / "app.py").write_bytes(self.files["app.py"])
        changed = self.session.request("open", target=self.target)
        self.assertIsNone(options_for(None, changed, "0"))

    def test_invalidation_stays_in_python(self):
        self.project(GUARDED.replace(b"refresh_on=", b"invalidate_on="))
        d = self.dialog("0.1.1")
        self.assertFalse(d.connection.isVisible())
        self.assertIn("first.success", d.notice.text())
        d.rows.setText("2")
        self.assertIn("page_size=2", self.review(d.operation()))


if __name__ == "__main__":
    unittest.main()

"""Offscreen native editor checks. Run explicitly with the installed Qt pair."""

import os
import unittest
from copy import deepcopy

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QWidget,
)

from hug_studio.canvas import Canvas, _form, _page


def shipping():
    fields = [
        {"name": "weight", "type": "float", "required": True, "control": "number"},
        {"name": "international", "required": False, "control": "checkbox"},
    ]
    names = [f["name"] for f in fields]
    return {
        "name": "calculate_shipping",
        "description": "Calculate the cost of shipping a package.",
        "defaults": {
            "button": {"value": "Calculate Shipping"},
            "order": {"value": names},
            "fields": {
                name: {"label": {"value": name.title()}, "hint": {"value": None}}
                for name in names
            },
        },
        "fields": fields,
        "html": "<b>Ignore browser markup</b>",
    }


def node(kind, *children, target=None, fields=(), **props):
    return {
        "kind": kind,
        "target": target,
        "properties": {k: {"value": v} for k, v in props.items()},
        "fields": list(fields),
        "children": list(children),
    }


class CanvasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Run in an offscreen Qt process.")

    def setUp(self):
        self.canvas = Canvas()
        self.addCleanup(self.canvas.close)
        self.canvas.resize(620, 680)
        self.hits = []
        self.canvas.selected.connect(self.hits.append)

    def render(self, opened, selection, overrides=None, projected=None):
        self.canvas.show_model(opened, overrides or {}, projected or opened, selection)
        self.canvas.show()
        self.app.processEvents()
        self.app.processEvents()

    def handles(self):
        return {
            w.property("canvasKey"): w
            for w in self.canvas.findChildren(QPushButton, "canvasLayer")
        }

    def click(self, key):
        handles = self.handles()
        marker = handles[key]
        pos = marker.mapTo(self.canvas.viewport(), marker.rect().center())
        under = self.canvas.viewport().childAt(pos)
        self.assertEqual(under, marker)
        QTest.mouseClick(under, Qt.LeftButton)
        self.assertTrue(marker.hasFocus())
        self.assertEqual(self.hits[-1], key)
        self.assertEqual([k for k, h in handles.items() if h.isChecked()], [key])
        self.assertEqual(
            [k for k, h in handles.items() if h.focusPolicy() & Qt.TabFocus], [key]
        )

    def test_move_pointer_keyboard_and_cancel(self):
        self.canvas.movable = True
        self.render(shipping(), "weight")
        requests = []
        self.canvas.place.connect(lambda *args: requests.append(args))
        one, two = (self.handles()[k] for k in ("weight", "international"))
        point = two.rect().center()
        point.setY(two.height() - 10)
        point = one.mapFromGlobal(two.mapToGlobal(point))
        for cancel in (True, False):
            QTest.mousePress(one, Qt.LeftButton)
            QTest.mouseMove(one, point)
            self.assertTrue(self.canvas.guide.isVisible())
            if cancel:
                QTest.keyClick(one, Qt.Key_Escape)
            QTest.mouseRelease(one, Qt.LeftButton, pos=point)
            self.assertFalse(self.canvas.guide.isVisible())
            self.assertEqual(len(requests), int(not cancel))
        QTest.keyClick(one, Qt.Key_Down, Qt.AltModifier)
        self.assertEqual(
            requests,
            [("weight", "international", "after"), ("weight", "weight", "down")],
        )
        self.assertEqual(self.hits, [])

    def test_draft_select_reopen_and_no_action(self):
        before = shipping()
        draft = {
            "button": "Get quote",
            "title": "Postage",
            "result_label": "Total",
            "order": ["international", "weight"],
            "fields": {"weight": {"label": "Mass <kg>", "hint": "Include packaging"}},
        }
        self.render(before, "international", draft)
        handles = self.handles()
        self.assertEqual(
            set(handles), {"@form", "weight", "international", "@button", "@result"}
        )
        self.assertLess(handles["international"].y(), handles["weight"].y())
        self.assertEqual(handles["weight"].accessibleName(), "Mass <kg>")
        text = [w.text() for w in self.canvas.findChildren(QLabel)]
        self.assertTrue(any("Include packaging" in value for value in text))
        self.assertFalse(any("Ignore browser" in value for value in text))
        self.assertFalse(
            any(w.isEnabled() for w in self.canvas.findChildren(QLineEdit))
        )
        submits = [
            b for b in self.canvas.findChildren(QPushButton) if b.text() == "Get quote"
        ]
        self.assertEqual(len(submits), 1)
        self.assertFalse(submits[0].isEnabled())
        self.assertEqual(self.hits, [])
        self.click("weight")
        self.click("@button")
        self.canvas.select("@result")
        self.assertEqual(self.hits, ["weight", "@button"])
        self.assertTrue(handles["@result"].isChecked())
        self.render(before, "weight")
        self.assertEqual(self.handles()["weight"].accessibleName(), "Weight")
        self.assertEqual(before, shipping())

    def test_label_update_keeps_the_other_fields_and_focus(self):
        opened = shipping()
        self.render(opened, "weight")
        handles = self.handles()
        handles["weight"].setFocus()
        other = self.canvas.findChild(QWidget, "international")
        self.assertIsNotNone(other)
        for name in ("Weight in kg", "Weight & packaging", "Weight"):
            self.render(
                opened,
                "weight",
                {"fields": {"weight": {"label": name, "hint": "Check units"}}},
            )
            self.assertIs(self.canvas.findChild(QWidget, "international"), other)
            self.assertIs(self.handles()["weight"], handles["weight"])
            self.assertTrue(handles["weight"].hasFocus())
            self.assertEqual(handles["weight"].accessibleName(), name)
            control = self.canvas.findChild(QLineEdit, "weight")
            self.assertFalse(control.isEnabled())
            self.assertTrue(control.isVisible())
            self.assertEqual(control.accessibleName(), name)
            self.assertEqual(control.accessibleDescription(), "Required. Check units")
        self.render(opened, "weight", {"order": ["international", "weight"]})
        fresh = self.handles()
        self.assertLess(fresh["international"].y(), fresh["weight"].y())
        self.canvas.clear_view()
        self.assertFalse(self.handles())
        self.render(opened, "weight")
        weight = self.handles()["weight"]
        QTest.mouseClick(weight, Qt.LeftButton)
        self.assertIs(self.canvas.focusWidget(), weight)
        self.assertTrue(weight.isChecked())
        self.assertEqual(self.hits, ["weight"])

    def test_projected_page_order_nested_focus_and_resize(self):
        root = node(
            "column",
            node("heading", text="Dispatches", level="1"),
            node("row", node("text", text="Public"), node("link", label="About")),
            node(
                "form", target="create_post", fields=["text", "_actor"], button="Share"
            ),
            node("table", target="latest", fields=["text", "created", "user._email"]),
        )
        page = {"page": {"root": root}}
        old = {"page": {"root": node("text", text="Previous")}}
        self.render(old, "0", projected=page)
        handles = self.handles()
        self.assertEqual(
            set(handles), {"0", "0.0", "0.1", "0.1.0", "0.1.1", "0.2", "0.3"}
        )
        self.assertEqual(handles["0.0"].accessibleName(), "Dispatches")
        self.assertEqual(handles["0.2"].accessibleName(), "Share")
        self.assertLess(handles["0.1.0"].x(), handles["0.1.1"].x())
        self.click("0.0")
        for key, expected in [
            (Qt.Key_Down, "0.1"),
            (Qt.Key_Right, "0.1.0"),
            (Qt.Key_Space, "0.1.0"),
            (Qt.Key_Left, "0.1"),
            (Qt.Key_End, "0.3"),
            (Qt.Key_Home, "0"),
            (Qt.Key_Return, "0"),
        ]:
            QTest.keyClick(self.app.focusWidget(), key)
            self.assertEqual(self.hits[-1], expected)
            self.assertTrue(handles[expected].hasFocus())
        self.canvas.resize(460, 650)
        self.app.processEvents()
        self.app.processEvents()
        self.click("0.1.1")
        self.assertEqual(len(self.hits), 9)
        plan = _page(root, {})
        self.assertEqual(plan["children"][3]["columns"], ["Text", "Created"])
        self.assertNotIn("_email", str(plan))
        self.assertNotIn("_actor", str(plan))

    def test_root_shared_section_keeps_one_selectable_layer(self):
        helper = {
            "name": "notice",
            "uses": [{"page": "home", "path": []}],
            "root": node(
                "column",
                node("heading", parameter="title"),
                node("text", text="No live rows."),
            ),
        }
        origin = node("section", section="notice", **{"arg.title": "Post board"})
        opened = {"page": {"name": "home", "root": origin}, "sections": [helper]}
        projected = deepcopy(opened["page"])
        projected["root"]["properties"]["arg.title"]["value"] = "Dispatches"
        self.render(opened, "0", projected={"page": projected})
        self.assertEqual(set(self.handles()), {"0"})
        self.assertEqual(self.handles()["0"].accessibleName(), "notice")
        text = [w.text() for w in self.canvas.findChildren(QLabel)]
        self.assertIn("Dispatches", text)
        self.assertIn("No live rows.", text)
        self.assertNotIn("Post board", text)
        self.click("0")
        helper["uses"][0]["page"] = "other"
        self.render(opened, "0")
        text = [w.text() for w in self.canvas.findChildren(QLabel)]
        self.assertNotIn("No live rows.", text)
        self.assertNotIn("Post board", text)

    def test_first_show_reveals_deep_selection_and_record_keys_stay_flat(self):
        self.canvas.resize(360, 375)
        opened = shipping()
        for i in range(26):
            name = f"record.mass_{i}"
            opened["fields"].append(
                {"name": name, "required": False, "control": "text"}
            )
            opened["defaults"]["order"]["value"].append(name)
            opened["defaults"]["fields"][name] = {
                "label": {"value": name},
                "hint": {"value": None},
            }
        self.render(opened, "record.mass_25")
        self.assertGreater(self.canvas.verticalScrollBar().value(), 0)
        self.click("record.mass_25")
        QTest.keyClick(self.app.focusWidget(), Qt.Key_Left)
        self.assertEqual(self.hits[-1], "record.mass_24")
        QTest.keyClick(self.app.focusWidget(), Qt.Key_Home)
        self.assertEqual(self.canvas.verticalScrollBar().value(), 0)
        self.click("@form")

    def test_wide_table_has_no_rows_and_all_headers_are_reachable(self):
        self.canvas.resize(346, 475)
        fields = ["very_long_column_name", *[f"col{i}" for i in range(12)]]
        root = node("table", target="latest", fields=fields)
        self.render({"page": {"root": root}}, "0")
        table = self.canvas.findChild(QTableWidget)
        self.assertFalse(table.isEnabled())
        self.assertEqual(table.rowCount(), 0)
        self.assertEqual(table.horizontalHeaderItem(12).text(), "Col11")
        bar = self.canvas.horizontalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(bar.maximum())
        self.app.processEvents()
        edge = table.mapTo(self.canvas.viewport(), table.rect().topRight())
        self.assertTrue(self.canvas.viewport().rect().contains(edge))

    def test_mixed_synthetic_controls_never_enable_a_picker(self):
        opened = shipping()
        for name, control in (
            ("result", "textarea"),
            ("tags", "repeatable_text"),
            ("destination", "select"),
            ("upload", "file"),
        ):
            field = {"name": name, "control": control, "required": True}
            if name == "destination":
                field["choices"] = ["local", "abroad"]
                opened["preview_choices"] = {"destination": 1}
            if name == "upload":
                field["file"] = {"max_bytes": 24000, "accept": "image/png"}
            opened["fields"].append(field)
            opened["defaults"]["order"]["value"].append(name)
            opened["defaults"]["fields"][name] = {
                "label": {"value": name},
                "hint": {"value": None},
            }
        self.render(opened, "upload")
        upload = self.canvas.findChild(QWidget, "upload")
        self.assertIsNotNone(upload)
        self.assertFalse(upload.isEnabled())
        from PySide6.QtWidgets import QComboBox

        self.assertEqual(
            self.canvas.findChild(QComboBox, "destination").currentText(), "abroad"
        )
        self.assertTrue(
            any(
                "24000 bytes" in l.text() and "image/png" in l.text()
                for l in upload.findChildren(QLabel)
            )
        )
        for action in upload.findChildren(QPushButton):
            self.assertFalse(action.isEnabled())
        outputs = self.canvas.findChildren(QPlainTextEdit, "result")
        self.assertEqual(
            sorted(w.toPlainText() for w in outputs), ["Example", "Example result"]
        )
        for output in outputs:
            self.assertFalse(output.isEnabled())

    def test_opaque_and_source_only_cannot_reuse_previous_fields(self):
        self.render(shipping(), "weight")
        self.render({"page": {"root": node("opaque")}}, "0")
        self.assertEqual(set(self.handles()), {"0"})
        self.render({"source_only": "Review <b>Python</b>."}, "")
        self.assertEqual(self.handles(), {})
        reason = next(
            label
            for label in self.canvas.findChildren(QLabel)
            if "Python" in label.text()
        )
        self.assertEqual(reason.textFormat(), Qt.PlainText)
        self.assertEqual(self.hits, [])

    def test_does_not_copy_source_defaults_or_evaluate_markup(self):
        opened = shipping()
        opened["fields"][0].update(control="nullable_text", default="private_value")
        opened["preview_rows"] = {"weight": 4}
        snapshot = deepcopy(opened)
        description = _form(opened, {})
        field = description["fields"][0]
        self.assertEqual(
            (field["control"], field["rows"], field["nullable"]), ("textarea", 4, True)
        )
        self.assertEqual(field["default"], "Example")
        self.assertNotIn("private_value", str(description))
        self.assertNotIn("Ignore browser", str(description))
        self.assertEqual(opened, snapshot)


if __name__ == "__main__":
    unittest.main()

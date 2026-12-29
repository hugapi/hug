"""Verify the installed surface editor's private protocol without a display."""

import json
import tempfile
import unittest
from pathlib import Path

from hug.surface import VERSION, document, load, node, save

from hug_studio.session import StudioError
from hug_studio.surface import Session


class SurfaceSession(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        model = document(
            "test",
            "Structure",
            node("column", node("row", key="stats")),
            tokens={"paper": "#123456"},
        )
        save(model, root / "surface.json")
        self.session = Session(root)
        self.call = self.session.request

    def test_reopen_and_inherit(self):
        first = self.call("project")["surface"]
        self.assertEqual(first["inherited"], {"stats": "row"})
        style = {
            "version": VERSION,
            "layout": "row",
            "layouts": {"stats": "column"},
            "tokens": {"paper": "#abcdef"},
        }
        reviewed = self.call("surface_review", style=style)
        self.assertIn("abcdef", reviewed["diff"])
        self.assertFalse(self.session.path.exists())
        saved = self.call("surface_save", ticket=reviewed["ticket"])
        self.assertEqual(saved["inheritedTokens"], {"paper": "#123456"})
        self.assertEqual(saved["model"]["root"]["children"][0]["kind"], "column")
        self.assertEqual(
            Session(self.session.path.parent).review()["style"], saved["style"]
        )
        with self.assertRaises(StudioError):
            self.call("surface_save", ticket=reviewed["ticket"])
        undo = self.call("surface_undo")
        self.assertTrue(self.session.path.exists())
        self.call("surface_save", ticket=undo["ticket"])
        self.assertFalse(self.session.path.exists())

    def test_failed_review_invalidates_and_external_edit_wins(self):
        style = self.call("project")["surface"]["style"]
        ticket = self.call("surface_review", style=style)["ticket"]
        with self.assertRaisesRegex(StudioError, "six-digit"):
            self.call("surface_review", style={**style, "tokens": {"paper": "red"}})
        with self.assertRaises(StudioError):
            self.call("surface_save", ticket=ticket)
        with self.assertRaises(StudioError):
            self.call("run")
        ticket = self.call("surface_review", style=style)["ticket"]
        other = json.dumps(style)
        self.session.path.write_text(other)
        with self.assertRaisesRegex(StudioError, "changed"):
            self.call("surface_save", ticket=ticket)
        self.assertEqual(self.session.path.read_text(), other)

    def test_choice_labels_round_trip_without_replacing_the_binding(self):
        root = self.session.path.parent
        source = root / "surface.json"
        stock = {
            "name": "stock",
            "type": "choice",
            "control": "select",
            "choices": ["Matte", "Satin"],
            "label": "Stock",
            "required": False,
        }
        form = node("form", key="print", fields=[stock], action=None, button="Estimate")
        save(document("test", "Paper", node("column", form)), source)
        before = source.read_bytes()
        editor = Session(root)
        style = editor.review()["style"]
        style["fields"] = {
            "print.stock": {"label": "Paper finish", "hint": "Choose one"}
        }
        review = editor.review(style)
        self.assertIn("Paper finish", review["diff"])
        editor.save(review["ticket"])
        model = Session(root).review()["model"]
        self.assertEqual(
            model["root"]["children"][0]["fields"],
            [{**stock, "label": "Paper finish", "hint": "Choose one"}],
        )
        with self.assertRaisesRegex(ValueError, "Only text"):
            editor.review({**style, "fields": {"print.stock": {"control": "text"}}})
        editor.save(editor.review(undo=True)["ticket"])
        self.assertEqual(source.read_bytes(), before)
        self.assertEqual(load(source)["root"]["children"][0]["fields"], [stock])

    def test_type_change_can_be_repaired_without_losing_labels(self):
        root = self.session.path.parent
        source = root / "surface.json"
        field = {
            "name": "memo",
            "type": "str",
            "control": "text",
            "required": True,
            "label": "Memo",
        }
        form = node("form", key="record", action=None, fields=[field], button="Review")
        model = document("test", "Test", node("column", form))
        save(model, source)
        editor = Session(root)
        style = editor.review()["style"]
        style["fields"] = {"record.memo": {"control": "textarea", "label": "Reference"}}
        editor.save(editor.review(style)["ticket"])
        model["root"]["children"][0]["fields"][0].update(type="int", control="number")
        save(model, source)
        original = source.read_bytes()
        editor = Session(root)
        projection = editor.review()
        self.assertIn("Incompatible controls", projection["warning"])
        with self.assertWarnsRegex(UserWarning, "record.memo"):
            loaded = load(source)
        self.assertEqual(projection["model"], loaded)
        self.assertEqual(
            loaded["root"]["children"][0]["fields"][0]["control"], "number"
        )
        style = projection["style"]
        with self.assertRaisesRegex(ValueError, "Only text"):
            editor.review(style)
        del style["fields"]["record.memo"]["control"]
        saved = editor.save(editor.review(style)["ticket"])
        self.assertFalse(saved["warning"])
        self.assertEqual(
            load(source)["root"]["children"][0]["fields"][0]["label"], "Reference"
        )
        restored = editor.save(editor.review(undo=True)["ticket"])
        self.assertIn("Incompatible controls", restored["warning"])
        self.assertEqual(original, source.read_bytes())

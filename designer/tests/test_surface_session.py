"""Verify the installed surface editor's private protocol without a display."""

import json
import tempfile
import unittest
from pathlib import Path

from hug.surface import VERSION, document, node, save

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

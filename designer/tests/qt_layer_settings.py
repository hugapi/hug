"""Request static edits through a private installed native editor. Never save."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from hug_studio.layer_settings import LayerSettings, can_configure
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qt_create import BIN, CLI, SUFFIX
from test_actor_runtime import AUTH
from test_runtime import protocol_args, source_argument

KEY = Qt.Key
APP = b"""from pathlib import Path
from typing import Literal
import hug
from auth import identify
Path(__file__).with_name("imported").touch()

hug.assets("/assets", directory="assets")
hug.assets(prefix="/gallery/media", directory="photos-canary")

def add(title: str, *, _actor: str):
    raise AssertionError("no writes")

def books(*, _actor: str, category: Literal["art", "science"] = "science", language: Literal["en", "fr"] = "en"):
    raise AssertionError("no reads")

@hug.page("/library", provide={"_actor": identify})
def library(*, _actor):
    return hug.column(
        hug.image("/assets/desk.png", alt="Desk"),
        hug.link("More", "/news"),
        hug.form(add),
        hug.table(books, key="latest", columns=["title"], filters=["language"]),
    )

@hug.page("/news")
def news():
    return hug.link("Browse", "/library")
"""


class Settings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def project(self, page="library", source=APP, *, limited=False):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.files = {"app.py": source, "auth.py": AUTH}
        for name, data in self.files.items():
            (self.root / name).write_bytes(data)
        self.addCleanup(self.unchanged)
        scope = ["--project", str(self.root)]
        if limited:
            scope = [
                "--source",
                source_argument(self.root / "app.py"),
                "--function",
                page,
            ]
        args = [*scope, "--hug", str(CLI), *protocol_args()]
        self.session = self.enterContext(
            Session(BIN / ("hug-studio" + SUFFIX), args, native=True)
        )
        targets = self.session.request("project")["targets"]
        self.index = next(i for i, t in enumerate(targets) if t["name"] == page)
        self.doc = self.session.request("open", target=self.index)

    def unchanged(self):
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()}, self.files
        )

    def dialog(self, selection):
        self.assertTrue(can_configure(self.doc, selection))
        d = LayerSettings(None, self.doc, selection)
        self.addCleanup(d.close)
        d.open()
        self.app.processEvents()
        self.assertFalse(d.review.isEnabled())
        if self.doc.get("actor"):
            self.assertIn("identify", d.summary.text())
            self.assertIn("auth.py", d.summary.text())
        return d

    def review(self, op):
        result = self.session.request(
            "manage",
            target=self.index,
            revision=self.doc["revision"],
            mode="review",
            operation=op,
        )
        self.assertTrue(result["digest"])
        if self.doc.get("actor") and op["kind"] == "set_table_filters":
            self.assertIn("identify", str(result["review"]))
        return result

    def test_root_link_discloses_provider_and_reviews_only_visible_routes(self):
        self.project("news")
        d = self.dialog("0")
        self.assertFalse(d.route.isEditable())
        self.assertTrue(d.label.hasFocus())
        self.assertIn("provider", d.notice.text())
        self.assertIn("address", d.notice.text())
        self.assertEqual(d.route.currentData()["route"], "/library")
        d.label.setText("  ")
        d.route.setCurrentIndex(0)
        self.assertFalse(d.review.isEnabled())
        d.label.setText("Read more")
        self.assertFalse(d.review.isEnabled())
        d.route.setCurrentIndex(d.route.findText("news · /news"))
        self.assertNotIn("provider", d.notice.text())
        op = d.operation()
        self.assertEqual(
            op,
            {
                "kind": "set_link",
                "path": [],
                "destination": "/news",
                "label": "Read more",
            },
        )
        with self.assertRaises(StudioError):
            self.review(op | {"destination": "/absent"})
        QTest.keyClick(d.label, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertIn(
            'hug.link("Read more", "/news")', self.review(d.operation())["diff"]
        )

    def test_single_page_scope_excludes_hidden_routes(self):
        self.project("news", limited=True)
        d = self.dialog("0")
        self.assertEqual(d.route.count(), 2)
        self.assertIsNone(d.route.currentData())
        d.label.setText("New text")
        self.assertFalse(d.review.isEnabled())
        QTest.keyClick(d.label, KEY.Key_Tab)
        self.assertTrue(d.route.hasFocus())
        QTest.keyClick(d.route, KEY.Key_Down)
        self.assertEqual(d.operation()["destination"], "/news")
        with self.assertRaises(StudioError):
            self.review(d.operation() | {"destination": "/library"})

    def test_missing_destination_requires_explicit_choice(self):
        self.project(source=APP.replace(b'"More", "/news"', b'"More", "/gone"'))
        d = self.dialog("0.1")
        self.assertEqual(d.route.currentIndex(), 0)
        d.label.setText("Browse")
        self.assertFalse(d.review.isEnabled())
        d.route.setCurrentIndex(d.route.findText("library · /library · Guarded"))
        self.assertIn("grants no access", str(self.review(d.operation())["review"]))

    def test_image_uses_only_mounted_paths_and_explicit_alternative(self):
        self.project()
        d = self.dialog("0.0")
        self.assertEqual(
            (d.mount.currentData(), d.filename.text(), d.alt.text()),
            ("/assets", "desk.png", "Desk"),
        )
        self.assertFalse(d.mount.isEditable())
        self.assertNotIn(
            "photos-canary", str([d.mount.itemText(i) for i in range(d.mount.count())])
        )
        self.assertIn("does not protect", d.notice.text())
        d.mount.setCurrentIndex(d.mount.findData("/gallery/media"))
        for bad in (
            "",
            "/desk.png",
            "../desk.png",
            "a//b.png",
            ".hidden.png",
            "desk.svg",
            "https://invalid/desk.jpg",
        ):
            d.filename.setText(bad)
            self.assertFalse(d.review.isEnabled(), bad)
        d.filename.setText("art/desk.PNG")
        d.alt.setText(" ")
        self.assertFalse(d.review.isEnabled())
        QTest.keyClick(d.decorative, KEY.Key_Space)
        self.assertFalse(d.alt.isEnabled())
        op = d.operation()
        self.assertEqual(
            op,
            {
                "kind": "set_image",
                "path": [0],
                "image_path": "/gallery/media/art/desk.PNG",
                "alt": "",
            },
        )
        self.assertIn(
            'hug.image("/gallery/media/art/desk.PNG", alt="")', self.review(op)["diff"]
        )
        QTest.keyClick(d.decorative, KEY.Key_Space)
        self.assertFalse(d.review.isEnabled())
        d.alt.setText("Library entrance")
        self.assertIn('alt="Library entrance"', self.review(d.operation())["diff"])

    def test_implicit_key_needs_explicit_input_and_collision_fails_in_review(self):
        self.project()
        d = self.dialog("0.2")
        self.assertIn("add · inferred", d.summary.text())
        self.assertIsNone(d.filters)
        for bad in ("invalid key", "new.key", "clé", ""):
            d.key.setText(bad)
            self.assertFalse(d.review.isEnabled())
        QTest.keyClicks(d.key, "add")
        self.assertIn("Pin the current", str(self.review(d.operation())["review"]))
        d.key.setText("latest")
        with self.assertRaises(StudioError):
            self.review(d.operation())
        d.key.setText("new-book")
        self.assertEqual(
            d.operation(), {"kind": "set_component_key", "path": [2], "key": "new-book"}
        )
        self.assertIn(
            "Pending session feedback", str(self.review(d.operation())["review"])
        )

    def test_table_filter_order_removal_and_key_are_independent(self):
        self.project()
        d = self.dialog("0.3")
        self.assertEqual(d.key.text(), "latest")
        self.assertEqual(d.filters.count(), 2)
        self.assertIn("Default · science", d.detail.text())
        self.assertIn("art, science", d.detail.text())
        self.assertIn("URLs, bookmarks and logs", d.notice.text())
        self.assertIn("language", d.order.text())
        d.key.setText("recent")
        self.assertFalse(d.filters.isEnabled())
        self.assertIn("pagination links", str(self.review(d.operation())["review"]))
        d.key.setText("latest")
        self.assertTrue(d.filters.isEnabled())
        self.assertFalse(d.review.isEnabled())
        QTest.keyClick(d.key, KEY.Key_Tab)
        self.assertTrue(d.filters.hasFocus())
        self.assertEqual(
            d.filters.currentItem().data(Qt.ItemDataRole.AccessibleDescriptionRole),
            d.detail.text(),
        )
        QTest.keyClick(d.filters, KEY.Key_Space)
        self.assertFalse(d.key.isEnabled())
        QTest.keyClick(d.filters, KEY.Key_Tab)
        self.assertTrue(d.review.hasFocus())
        QTest.keyClick(d.review, KEY.Key_Backtab)
        self.assertTrue(d.filters.hasFocus())
        op = d.operation()
        self.assertEqual(
            op,
            {
                "kind": "set_table_filters",
                "path": [3],
                "filters": ["language", "category"],
            },
        )
        self.assertIn("Visitors", str(self.review(op)["review"]))
        with self.assertRaises(StudioError):
            self.review(op | {"filters": ["_actor"]})
        QTest.keyClick(d.filters, KEY.Key_Down)
        self.assertIn("en, fr", d.detail.text())
        QTest.keyClick(d.filters, KEY.Key_Space)
        QTest.keyClick(d.filters, KEY.Key_Space)
        self.assertEqual(d.operation()["filters"], ["category", "language"])
        self.assertEqual(op["filters"], ["language", "category"])
        QTest.keyClick(d.filters, KEY.Key_Space)
        QTest.keyClick(d.filters, KEY.Key_Up)
        QTest.keyClick(d.filters, KEY.Key_Space)
        self.assertEqual(d.operation()["filters"], [])
        self.assertIn("Remove filters", str(self.review(d.operation())["review"]))

    def test_unverified_projections_and_invalid_selection_are_inert(self):
        self.project()
        for update, key in (
            ({"actor": None}, "0.2"),
            ({"source_only": True}, "0.0"),
            ({"shared": True}, "0.3"),
            ({"site_repair": True}, "0.0"),
            ({"repair": True}, "0.3"),
            ({"site_error": "unresolved"}, "0.3"),
            ({"site_routes": []}, "0.1"),
            ({"asset_prefixes": []}, "0.0"),
            ({}, "0.8"),
            ({}, "0"),
        ):
            self.assertFalse(can_configure(self.doc | update, key))
        self.doc["available_filters"] = {}
        d = self.dialog("0.3")
        self.assertIsNone(d.filters)
        d.key.setText("other")
        self.assertEqual(d.operation()["kind"], "set_component_key")
        d.reject()
        self.doc["page"]["root"]["children"][0]["kind"] = "opaque"
        self.assertFalse(can_configure(self.doc, "0.1"))
        blocked = LayerSettings(None, self.doc, "0.1")
        self.addCleanup(blocked.close)
        self.assertFalse(blocked.review.isEnabled())
        with self.assertRaises(ValueError):
            blocked.operation()

    def test_provider_changed_after_open_blocks_review(self):
        self.project()
        d = self.dialog("0.1")
        d.label.setText("Read the latest")
        self.files["auth.py"] += b"\n# external edit\n"
        (self.root / "auth.py").write_bytes(self.files["auth.py"])
        with self.assertRaises(StudioError):
            self.review(d.operation())
        self.assertEqual(d.label.text(), "Read the latest")
        QTest.keyClick(d.label, KEY.Key_Escape)
        self.assertEqual(d.result(), QDialog.DialogCode.Rejected)


if __name__ == "__main__":
    unittest.main()

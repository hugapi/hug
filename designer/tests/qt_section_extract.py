"""Extract a literal public display group with the installed native editor."""

import os
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel

from hug_studio.desktop import Studio
from hug_studio.section_extract import SectionExtractDialog, can_extract
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qt_desktop as qt
import qt_page_lifecycle as lifecycle
from qt_page_conflict import APP, AUTH
from test_runtime import HUG, SUFFIX, protocol_args, source_argument

KEY = Qt.Key
PREFIX = (
    b"import hug\n"
    + qt.MARKER
    + b'''

def unrelated(name: str):
    """Hidden developer instructions."""
    return name


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Library"),
'''
)
SOURCE = (
    PREFIX
    + b"""        hug.row(
            # Instructions for all pages
            hug.heading("Pickup", level=2),
            hug.column(hug.text("Bring a card.")),
        ),  # only in this spot
    )
"""
)
EXTRACTED = (
    PREFIX
    + b"""        pickup(),  # only in this spot
    )


def pickup():
    return hug.row(
        # Instructions for all pages
        hug.heading("Pickup", level=2),
        hug.column(hug.text("Bring a card.")),
    )
"""
)
GUARDED = APP.replace(
    b", editor)", b', hug.row(hug.text("Guarded instructions")), editor)'
)
OP = {"kind": "extract_section", "name": "pickup", "path": [1]}


class Extract(unittest.TestCase):
    wait = qt.Desktop.wait
    replay = lifecycle.PageLifecycle.replay
    review = lifecycle.PageLifecycle.review
    click = lifecycle.PageLifecycle.click

    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Use an isolated offscreen Qt process.")

    def project(self, source=SOURCE):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.root / "app.py"
        self.path.write_bytes(source)
        if source == GUARDED:
            (self.root / "auth.py").write_bytes(AUTH)
        self.addCleanup(self.check_private)
        self.session = self.enterContext(
            Session(
                HUG.with_name("hug-studio" + SUFFIX),
                [
                    "--source",
                    source_argument(self.path),
                    "--function",
                    "home",
                    "--hug",
                    str(HUG),
                    *protocol_args(),
                ],
                native=True,
            )
        )
        self.doc = self.session.request("open", target=0)

    def check_private(self):
        self.assertFalse((self.root / "imported").exists())
        self.assertFalse(self.path.with_suffix(".hug.toml").exists())

    def dialog(self, doc, selection="0.1"):
        d = SectionExtractDialog(None, doc, selection)
        self.addCleanup(d.close)
        d.open()
        self.app.processEvents()
        self.assertFalse(d.review.isEnabled())
        return d

    def check_review(self, operation):
        return self.session.request(
            "manage",
            target=0,
            revision=self.doc["revision"],
            mode="review",
            operation=operation,
        )

    def test_nested_column_keyboard_name_validation_and_exact_review(self):
        self.project()
        d = self.dialog(self.doc, "0.1.1")
        self.assertTrue(d.name.hasFocus())
        self.assertEqual(d.name.accessibleName(), "Section function name")
        self.assertIn("app.py", d.summary.text())
        self.assertIn("column at layer 0.1.1", d.summary.text())
        self.assertIn("public Python function", d.effects.text())
        self.assertIn("No route", d.effects.text())
        self.assertNotIn(
            "Hidden developer", " ".join(item.text() for item in d.findChildren(QLabel))
        )
        for invalid in (
            "",
            " ",
            "é",
            "1helper",
            "_private",
            "a.b",
            "x()",
            "class",
            "hug",
            "home",
        ):
            d.name.setText(invalid)
            self.assertFalse(d.review.isEnabled())
            self.assertTrue(d.problem.text())
            d.accept()
            self.assertTrue(d.isVisible())
            with self.assertRaises(ValueError):
                d.operation()
        d.name.selectAll()
        QTest.keyClicks(d.name, "pickup_2")
        self.assertTrue(d.review.isEnabled())
        QTest.keyClick(d.name, KEY.Key_Tab)
        self.assertTrue(d.review.hasFocus())
        QTest.keyClick(d.review, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(d.operation(), dict(OP, path=[1, 1], name="pickup_2"))
        reviewed = self.check_review(d.operation())
        self.assertIn("def pickup_2():", reviewed["diff"])
        self.assertIn("discoverable", str(reviewed["review"]))
        self.assertNotIn("Hidden developer", str(reviewed))
        self.assertEqual(self.path.read_bytes(), SOURCE)

    def test_guarded_group_and_forged_operation_are_denied(self):
        self.project(GUARDED)
        self.assertEqual(self.doc["actor"]["name"], "identify")
        self.assertFalse(can_extract(self.doc, "0.1"))
        d = self.dialog(self.doc)
        self.assertFalse(d.name.isEnabled())
        self.assertNotIn(
            "Guarded instructions",
            " ".join(item.text() for item in d.findChildren(QLabel)),
        )
        with self.assertRaises(ValueError):
            d.operation()
        with self.assertRaises(StudioError):
            self.check_review(OP)
        self.assertEqual(self.path.read_bytes(), GUARDED)
        self.assertEqual((self.root / "auth.py").read_bytes(), AUTH)

    def test_wrong_placement_or_incomplete_projection_is_unavailable(self):
        self.project()
        self.assertTrue(can_extract(self.doc, "0.1"))
        for key in (None, "0", "0.0", "0.1.0", "0.2", "0.1.1.1"):
            self.assertFalse(can_extract(self.doc, key))
        for indices in ([], [0], [2], [1, 0]):
            with self.assertRaises(StudioError):
                self.check_review(dict(OP, path=indices))
        (route,) = self.doc["site_routes"]
        for changes in (
            {"site_routes": []},
            {"site_routes": [route, route]},
            {"site_routes": [dict(route, guarded=True)]},
            {"site_routes": [dict(route, route="/changed")]},
            {"revision": ""},
            {"readonly": "unknown"},
            {"site_error": "missing route"},
            {"repair": {"stale": True}},
        ):
            self.assertFalse(can_extract(self.doc | changes, "0.1"))
        for changes in (
            {"properties": {"key": {"value": "pickup"}}},
            {"kind": "form"},
            {"kind": "table"},
            {"kind": "opaque"},
            {"kind": "section"},
            {"children": []},
            {"binding": "shared"},
        ):
            altered = deepcopy(self.doc)
            altered["page"]["root"]["children"][1]["children"][1].update(changes)
            self.assertFalse(can_extract(altered, "0.1"))
        self.assertEqual(self.path.read_bytes(), SOURCE)

    def test_keyed_or_interactive_group_rejected_by_dialog_and_editor(self):
        source = SOURCE.replace(
            b'hug.heading("Library"),', b"hug.row(hug.form(unrelated)),"
        ).replace(
            b"        ),  # only", b'            key="pickup",\n        ),  # only'
        )
        self.project(source)
        for index in (0, 1):
            self.assertFalse(can_extract(self.doc, f"0.{index}"))
            with self.assertRaises(StudioError):
                self.check_review(dict(OP, path=[index]))
        self.assertEqual(self.path.read_bytes(), source)

    def test_import_placement_does_not_replace_provider_check(self):
        source = b"VERSION = 2\n" + SOURCE
        self.project(source)
        self.assertIn("site_unavailable", self.doc)
        d = self.dialog(self.doc)
        d.name.setText("pickup")
        reviewed = self.check_review(d.operation())
        self.assertEqual(
            self.replay(source, reviewed["diff"]), b"VERSION = 2\n" + EXTRACTED
        )
        self.assertEqual(self.path.read_bytes(), source)

    def test_provider_added_before_review_retires_the_public_selection(self):
        self.project()
        d = self.dialog(self.doc)
        d.name.setText("pickup")
        self.assertTrue(d.review.isEnabled())
        self.path.write_bytes(GUARDED)
        (self.root / "auth.py").write_bytes(AUTH)
        with self.assertRaises(StudioError):
            self.check_review(d.operation())
        self.assertEqual(self.path.read_bytes(), GUARDED)
        self.assertEqual((self.root / "auth.py").read_bytes(), AUTH)

    def test_second_display_group_beside_existing_section(self):
        source = SOURCE.replace(
            b'        hug.heading("Library"),', b"        welcome(),"
        ).replace(
            b'@hug.page("/")',
            b'def welcome():\n    return hug.heading("Library")\n\n\n@hug.page("/")',
        )
        self.project(source)
        self.assertTrue(self.doc.get("shared"))
        self.assertFalse(can_extract(self.doc, "0.0"))
        self.assertTrue(can_extract(self.doc, "0.1"))
        self.assertIn("pickup()", self.check_review(OP)["diff"])
        self.assertEqual(self.path.read_bytes(), source)

    def window_for_page(self):
        self.project()
        self.window = w = Studio(self.session)
        w.watch.stop()
        self.addCleanup(qt.Desktop.retire, w)
        self.addCleanup(self.dismiss)
        w.show()
        self.wait(lambda: w.draft and not w.pending)
        self.action = w.commands["extract_section"]
        self.assertIn(self.action, w.tree.actions())
        w.select("0")
        self.assertFalse(self.action.isEnabled())
        w.select("0.0")
        self.assertFalse(self.action.isEnabled())
        w.select("0.1")
        self.assertTrue(self.action.isEnabled())
        return w

    def dismiss(self):
        if modal := self.app.activeModalWidget():
            modal.reject()

    def command(self, name="pickup"):
        self.action.trigger()
        self.wait(
            lambda: isinstance(self.app.activeModalWidget(), SectionExtractDialog)
        )
        d = self.app.activeModalWidget()
        self.wait(d.name.hasFocus)
        QTest.keyClicks(d.name, name)
        QTest.keyClick(d.name, KEY.Key_Return)
        return d

    def check_state(self, source):
        w = self.window
        self.assertEqual(self.path.read_bytes(), source)
        self.assertEqual(w.draft.opened["name"], "home")
        self.assertEqual(w.draft.opened["page"]["route"], "/")
        extracted = source == EXTRACTED
        names = [t["name"] for t in w.targets if not t.get("removed")]
        self.assertCountEqual(names, ["home", "pickup"] if extracted else ["home"])
        w.select("0.1")
        self.assertEqual(w.nodes["0.1"]["kind"], "section" if extracted else "row")
        self.assertEqual(self.action.isEnabled(), not extracted)
        if extracted:
            (helper,) = w.draft.opened["sections"]
            self.assertEqual(helper["name"], "pickup")
            self.assertEqual(helper["uses"], [{"page": "home", "path": [1]}])
            self.assertTrue(w.commands["edit_section"].isEnabled())

    def test_review_cancel_save_undo_redo_and_function_launch_scope(self):
        w = self.window_for_page()
        d = self.command()
        self.review(EXTRACTED, "discoverable by its public name")
        QTest.keyClick(self.app.focusWidget(), KEY.Key_Escape)
        self.wait(d.isVisible)
        self.assertEqual(d.name.text(), "pickup")
        self.assertEqual(self.path.read_bytes(), SOURCE)
        QTest.keyClick(d.name, KEY.Key_Return)
        self.click(self.review(EXTRACTED, "No route is added"))
        self.check_state(EXTRACTED)
        for action, source in (
            ("Undo page change", SOURCE),
            ("Redo page change", EXTRACTED),
        ):
            self.assertTrue(w.reverse_page.isEnabled())
            self.assertEqual(w.reverse_page.text(), action)
            w.reverse_page.trigger()
            self.click(self.review(source, "discoverable", action))
            self.check_state(source)

    def test_collision_retry_then_external_change_keeps_name_and_external_bytes(self):
        w = self.window_for_page()
        d = self.command("unrelated")
        self.wait(lambda: not w.pending and d.isVisible())
        self.assertTrue(d.review_error.isVisible())
        self.assertEqual(d.name.text(), "unrelated")
        self.assertEqual(self.path.read_bytes(), SOURCE)
        d.name.selectAll()
        QTest.keyClicks(d.name, "pickup")
        QTest.keyClick(d.name, KEY.Key_Return)
        save = self.review(EXTRACTED, "No route is added")
        changed = SOURCE + b"\n# Keep this edit.\n"
        self.path.write_bytes(changed)
        self.click(save)
        self.assertTrue(d.isVisible())
        self.assertTrue(d.review_error.isVisible())
        self.assertEqual(d.name.text(), "pickup")
        self.assertFalse(w.reverse_page.isEnabled())
        self.assertEqual(self.path.read_bytes(), changed)

    def test_unsaved_wording_disables_group_extraction(self):
        w = self.window_for_page()
        w.select("0.0")
        qt.Desktop.type_text(self, "text", "Draft")
        w.select("0.1")
        self.assertTrue(w.draft.dirty)
        self.assertFalse(self.action.isEnabled())
        self.assertEqual(self.path.read_bytes(), SOURCE)


if __name__ == "__main__":
    unittest.main()

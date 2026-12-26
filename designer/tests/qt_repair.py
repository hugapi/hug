"""Exercise explicit input repairs through the installed editor, without imports."""

import os
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel

from hug_studio.repair import RepairDialog, can_repair
from hug_studio.session import Session, StudioError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_form_section_runtime as shared
from test_actor_runtime import AUTH
from test_field_repair_runtime import EDITED, ORIGINAL, PAGE, PROTECTED, expected
from test_runtime import HUG, SUFFIX, protocol_args, source_argument

KEY = Qt.Key
REPLY = PAGE.replace(b"home(", b"reply(").replace(b"about(", b"other(")
RENAMED = (
    shared.WRITER.replace(b"note: str", b"message: str")
    .replace(b"if note ==", b"if message ==")
    .replace(b"item, note]", b"item, message]")
)


class Repair(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.getenv("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Use QT_QPA_PLATFORM=offscreen")
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise RuntimeError("Use a separate offscreen Qt process.")

    def project(self, page=PAGE, *, name="home", narrow=False, **modules):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="Qt repair "))
        ).resolve()
        self.files = {"app.py": page, **{k + ".py": v for k, v in modules.items()}}
        for file, value in self.files.items():
            (self.root / file).write_bytes(value)
        self.addCleanup(self.unchanged)
        scope = (
            ["--source", source_argument(self.root / "app.py"), "--function", name]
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
        self.index = next(
            i
            for i, row in enumerate(self.targets)
            if row["file"] == "app.py" and row["name"] == name
        )
        self.current = self.session.request("open", target=self.index)
        self.previous = None

    def rename(self, file="posts.py", new=EDITED):
        self.files[file] = new
        (self.root / file).write_bytes(new)
        self.previous = self.current
        self.current = self.session.request("open", target=self.index)

    def unchanged(self):
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()}, self.files
        )

    def dialog(self):
        d = RepairDialog(None, self.current, self.targets, self.previous)
        self.addCleanup(d.close)
        d.open()
        self.app.processEvents()
        self.assertFalse(d.review.isEnabled())
        with self.assertRaises(ValueError):
            d.operation()
        return d

    def submit(self, d, review=None):
        self.assertTrue(d.review.isEnabled(), d.problem.text())
        mode = (
            {"mode": "save", "digest": review["digest"], "acknowledged": True}
            if review
            else {"mode": "review"}
        )
        return self.session.request(
            "manage",
            target=self.index,
            revision=self.current["revision"],
            operation=d.operation(),
            **mode,
        )

    def test_explicit_single_choice_by_keyboard(self):
        self.project(posts=ORIGINAL)
        self.assertFalse(can_repair(self.current, self.targets))
        self.rename()
        self.assertTrue(can_repair(self.current, self.targets))
        d = self.dialog()
        (combo,) = d.replacements
        self.assertTrue(combo.hasFocus())
        self.assertFalse(combo.isEditable())
        self.assertEqual(combo.accessibleName(), "Replacement input for first.text")
        for evidence in (
            "app.py",
            "home",
            "first calls send",
            "clear_on_success",
            "focus_on_success",
        ):
            self.assertIn(evidence, combo.accessibleDescription())
        self.assertEqual(
            [combo.itemData(i) for i in range(combo.count())], [None, "body", "note"]
        )
        d.accept()
        self.assertTrue(d.isVisible())
        QTest.keyClick(combo, KEY.Key_Down)
        QTest.keyClick(combo, KEY.Key_Tab)
        self.assertTrue(d.review.hasFocus())
        QTest.keyClick(d.review, KEY.Key_Return)
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(
            d.operation(),
            {
                "kind": "repair_field",
                "binding": "first",
                "baseline": self.previous["revision"],
                "old": "text",
                "new": "body",
            },
        )
        plan = self.submit(d)
        self.assertIn("focus_on_success='body'", plan["diff"])
        self.assertNotIn("private-canary", str(plan))

    def test_cross_file_choices_remain_separate_through_review_save_and_undo(self):
        self.project(posts=ORIGINAL, reply=REPLY)
        self.rename()
        d = self.dialog()
        first, second = d.replacements
        self.assertIn("app.py", first.accessibleDescription())
        self.assertIn("reply.py", second.accessibleDescription())
        first.setCurrentText("body")
        self.assertIn("1 of 2", d.problem.text())
        self.assertFalse(d.review.isEnabled())
        second.setCurrentText("note")
        self.assertEqual(
            d.operation(),
            {
                "kind": "repair_fields",
                "baseline": self.current["field_batch"]["baseline"],
                "choices": [{"id": 0, "new": "body"}, {"id": 1, "new": "note"}],
            },
        )
        plan = self.submit(d)
        self.assertEqual([f["path"] for f in plan["files"]], ["app.py", "reply.py"])
        self.assertEqual([p["name"] for p in plan["affected"]], ["reply"])
        self.unchanged()
        saved = self.submit(d, plan)
        self.assertEqual((self.root / "app.py").read_bytes(), expected(PAGE))
        self.assertEqual(
            (self.root / "reply.py").read_bytes(),
            expected(REPLY).replace(b"body", b"note"),
        )
        self.assertEqual((self.root / "posts.py").read_bytes(), EDITED)
        token = saved["reverse"]
        undo = self.session.request("reverse", token=token)
        self.assertIn("Undo restores stale form references", str(undo["review"]))
        self.session.request(
            "reverse", token=token, digest=undo["digest"], acknowledged=True
        )

    def test_changed_batch_invalidates_review_without_replacing_input_choices(self):
        self.project(posts=ORIGINAL, reply=REPLY)
        self.rename()
        d = self.dialog()
        for combo in d.replacements:
            combo.setCurrentText("body")
        operation = d.operation()
        review = self.submit(d)
        reopened = self.session.request("open", target=self.index)
        self.assertNotEqual(reopened["field_batch"]["baseline"], operation["baseline"])
        with self.assertRaises(StudioError):
            self.submit(d, review)
        self.assertEqual(d.operation(), operation)
        for invalid in ("items", "baseline"):
            partial = deepcopy(self.current)
            del partial["field_batch"][invalid]
            self.assertFalse(can_repair(partial, self.targets))

    def test_same_form_requires_distinct_replacements(self):
        page = PAGE.replace(b'focus_on_success="subject"', b'button="Again"')
        self.project(page, posts=ORIGINAL)
        self.rename(
            new=ORIGINAL.replace(b"subject: str, text: str", b"topic: str, body: str")
        )
        d = self.dialog()
        subject, text = d.replacements
        subject.setCurrentText("topic")
        text.setCurrentText("topic")
        self.assertFalse(d.review.isEnabled())
        self.assertIn("different replacement", d.problem.text())
        text.setCurrentText("body")
        self.assertIn('clear_on_success=["topic", "body"]', self.submit(d)["diff"])

    def test_cold_open_and_unverified_writer_never_suggest_exposure(self):
        self.project(posts=EDITED)
        self.assertFalse(can_repair(self.current, self.targets))
        d = self.dialog()
        self.assertEqual(d.replacements, [])
        self.assertNotIn("private-canary", d.problem.text())
        QTest.keyClick(d, KEY.Key_Escape)
        self.assertEqual(d.result(), QDialog.DialogCode.Rejected)

    def test_guarded_plain_form_has_no_repair_baseline(self):
        self.project(PROTECTED, posts=ORIGINAL)
        self.rename()
        self.assertFalse(can_repair(self.current, self.targets, self.previous))

    def test_historical_helper_requires_explicit_names_and_fresh_authority(self):
        self.project(shared.PLACED, name="desk", auth=AUTH, notes=shared.WRITER)
        self.rename("notes.py", RENAMED)
        self.assertFalse(can_repair(self.current, self.targets))
        self.assertTrue(can_repair(self.current, self.targets, self.previous))
        d = self.dialog()
        self.assertIn("Historical", d.summary.text())
        self.assertIn("may have changed", d.summary.text())
        self.assertIn("identify from auth.py", d.summary.text())
        self.assertTrue(d.section.hasFocus())
        self.assertIsNone(d.section.currentData())
        self.assertFalse(d.old.isEnabled())
        self.assertFalse(d.new.isEnabled())
        QTest.keyClick(d.section, KEY.Key_Down)
        self.assertEqual(d.section.currentData(), "note_form")
        for fact in ("save_note", "notes.py", "received _actor", "desk, returns"):
            self.assertIn(fact, d.details.text())
        self.assertIsNone(d.old.currentData())
        self.assertEqual(d.old.count(), 2)
        QTest.keyClick(d.section, KEY.Key_Tab)
        self.assertTrue(d.old.hasFocus())
        QTest.keyClick(d.old, KEY.Key_Down)
        self.assertEqual(d.old.currentData(), "note")
        self.assertIn("clear_on_success", d.old.currentText())
        self.assertIn("focus_on_success", d.old.currentText())
        QTest.keyClick(d.old, KEY.Key_Tab)
        self.assertTrue(d.new.hasFocus())
        self.assertEqual(d.new.text(), "")
        for invalid in ("note", "_actor", "class", "other.field"):
            d.new.setText(invalid)
            self.assertFalse(d.review.isEnabled())
        d.new.setText("unknown")
        with self.assertRaises(StudioError):
            self.submit(d)
        d.new.setText("message")
        self.assertFalse(d.old.isEnabled())
        self.assertEqual(
            d.operation(),
            {
                "kind": "repair_form_section",
                "section": "note_form",
                "old": "note",
                "new": "message",
            },
        )
        review = self.submit(d)
        self.assertEqual([p["name"] for p in review["affected"]], ["returns"])
        self.assertIn("Submit item, message to save_note", str(review["review"]))
        self.assertIn('clear_on_success=["message"]', review["diff"])
        self.assertNotIn('key="message"', review["diff"])
        for hidden in ("Retire", "private-canary", "notes.jsonl"):
            self.assertNotIn(hidden, " ".join(l.text() for l in d.findChildren(QLabel)))
        self.files["auth.py"] += b"# revised policy\n"
        (self.root / "auth.py").write_bytes(self.files["auth.py"])
        with self.assertRaises(StudioError):
            self.submit(d, review)
        self.assertEqual(d.new.text(), "message")
        d.new.clear()
        self.assertTrue(d.old.isEnabled())
        self.assertFalse(d.review.isEnabled())

    def test_fixed_heading_helper_repair_and_undo_preserve_writer_and_key(self):
        source = (
            shared.PLACED.replace(b"def note_form(*, title: str)", b"def note_form()")
            .replace(b"heading(title,", b'heading("Add a note",')
            .replace(b'note_form(title="Tools & repairs")', b"note_form()")
            .replace(b'note_form(title="Return notes")', b"note_form()")
        )
        self.project(source, name="desk", auth=AUTH, notes=shared.WRITER)
        self.rename("notes.py", RENAMED)
        d = self.dialog()
        d.section.setCurrentIndex(d.section.findData("note_form"))
        d.old.setCurrentIndex(d.old.findData("note"))
        d.new.setText("message")
        review = self.submit(d)
        self.unchanged()
        saved = self.submit(d, review)
        fixed = source.replace(b'["note"]', b'["message"]').replace(
            b'focus_on_success="note"', b'focus_on_success="message"'
        )
        self.assertEqual((self.root / "app.py").read_bytes(), fixed)
        self.assertEqual((self.root / "notes.py").read_bytes(), RENAMED)
        token = saved["reverse"]
        undo = self.session.request("reverse", token=token)
        self.assertIn("writer still uses message", str(undo["review"]))
        self.session.request(
            "reverse", token=token, digest=undo["digest"], acknowledged=True
        )

    def test_missing_or_partial_helper_evidence_is_insufficient(self):
        self.project(shared.PLACED, name="desk", auth=AUTH, notes=shared.WRITER)
        self.rename("notes.py", RENAMED)
        for missing in ("returns", "desk", "note_form"):
            limited = [t for t in self.targets if t["name"] != missing]
            self.assertFalse(can_repair(self.current, limited, self.previous))
        for changed in (
            {"settings": "other.py"},
            {"name": "returns"},
            {"actor": None},
            {"revision": self.current["revision"]},
        ):
            self.assertFalse(
                can_repair(self.current, self.targets, self.previous | changed)
            )
        partial = deepcopy(self.previous)
        partial["sections"][0]["partial"] = True
        self.assertFalse(can_repair(self.current, self.targets, partial))

    def test_function_only_launch_never_selects_shared_helper(self):
        self.project(
            shared.PLACED, name="desk", narrow=True, auth=AUTH, notes=shared.WRITER
        )
        self.rename("notes.py", RENAMED)
        self.assertFalse(can_repair(self.current, self.targets, self.previous))


if __name__ == "__main__":
    unittest.main()

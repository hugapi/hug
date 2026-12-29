"""Verify the installed surface editor's private protocol without a display."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import surface
from hug.surface import VERSION, document, load, node, save

from hug_studio.session import StudioError
from hug_studio.surface import Session


class SurfaceSession(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(Path, "home", return_value=Path(home)))
        self.enterContext(patch.dict(os.environ, HUG_STUDIO_HISTORY="on"))
        model = document(
            "test",
            "Structure",
            node("column", node("row", key="stats")),
            tokens={"paper": "#123456"},
        )
        save(model, root / "surface.json")
        self.session = Session(root)
        self.call = self.session.request

    def save_gap(self, size):
        style = {"version": VERSION, "tokens": {"gap": f"{size}px"}}
        proposal = self.call("surface_review", style=style)
        return self.call("surface_save", ticket=proposal["ticket"])

    @unittest.skipUnless(hasattr(surface, "place"), "requires grouping support")
    def test_order_editor_includes_surviving_move_during_repair(self):
        path = self.session.source
        model = load(path)
        children = model["root"]["children"]
        children[0]["children"].extend(node("text", key=k, value=k) for k in ("x", "y"))
        children.extend(node("text", key=k, value=k) for k in ("a", "b"))
        save(model, path)
        editor = Session(path.parent)
        style = editor.review()["style"]
        for key in ("b", "a"):
            style = editor.review(style, move=[key, "stats"])["style"]
        editor.save(editor.review(style)["ticket"])
        children.pop()
        save(model, path)
        editor = Session(path.parent)
        view = editor.review()
        self.assertEqual(view["childOrders"], {"stats": ["x", "y", "a"]})
        self.assertEqual(view["staleOrders"], ["stats"])
        draft = view["style"]
        del draft["placements"]["b"]
        draft["orders"]["stats"] = ["y", "x", "a"]
        editor.save(editor.review(draft)["ticket"])
        self.assertEqual(surface.child_orders(load(path)), {"stats": ["y", "x", "a"]})

    @unittest.skipUnless(hasattr(surface, "place"), "requires grouping support")
    def test_repair_keeps_created_layout_override(self):
        path = self.session.source
        model = load(path)
        children = model["root"]["children"]
        children.extend(node("text", key=k, value=k) for k in ("a", "b"))
        save(model, path)
        editor = Session(path.parent)
        style = editor.review(editor.review()["style"], move=["a", "aside", "row"])[
            "style"
        ]
        style["layouts"] = {"aside": "column"}
        editor.save(editor.review(style, move=["b", "stats"])["ticket"])
        children.pop()
        save(model, path)
        editor = Session(path.parent)
        view = editor.review()
        self.assertNotIn("Missing layouts", view["warning"])
        self.assertEqual(view["inherited"]["aside"], "row")
        del view["style"]["placements"]["b"]
        editor.save(editor.review(view["style"])["ticket"])
        self.assertEqual(surface.named_layouts(load(path))["aside"]["kind"], "column")

    @unittest.skipUnless(hasattr(surface, "place"), "requires grouping support")
    def test_repair_retains_independent_move(self):
        path = self.session.source
        model = load(path)
        children = model["root"]["children"]
        children.extend(node("text", key=k, value=k) for k in ("a", "b"))
        save(model, path)
        editor = Session(path.parent)
        style = editor.review()["style"]
        for key in ("b", "a"):
            style = editor.review(style, move=[key, "stats"])["style"]
        editor.save(editor.review(style)["ticket"])
        children.pop()
        save(model, path)
        editor = Session(path.parent)
        view = editor.review()
        self.assertEqual(view["repair"], {"placements": ["b"], "orders": ["stats"]})
        for category, keys in view["repair"].items():
            for key in keys:
                del view["style"][category][key]
        editor.save(editor.review(view["style"])["ticket"])
        self.assertEqual(load(path)["root"]["children"][0]["children"], [children[1]])

    @unittest.skipUnless(hasattr(surface, "place"), "requires grouping support")
    def test_group_history_preserves_both_fallbacks(self):
        path = self.session.source
        model = load(path)
        model["root"]["children"].append(node("text", key="notes", value="Keep"))
        save(model, path)
        source = path.read_bytes()
        editor = Session(path.parent)
        editor.save(
            editor.review({"version": VERSION, "tokens": {"gap": "5px"}})["ticket"]
        )
        legacy = editor.path.read_bytes()
        ordered = dict(editor.review()["style"], orders={"@root": ["notes", "stats"]})
        editor.save(editor.review(ordered)["ticket"])
        previous = editor.ordered.read_bytes()
        grouped = path.with_suffix(".style.3.json")
        draft = editor.request(
            "surface_move", style=ordered, move=["notes", "aside", "row"]
        )
        self.assertIn("+++ surface.style.3.json", draft["diff"])
        self.assertFalse(grouped.exists())
        editor.save(draft["ticket"])
        saved = grouped.read_bytes()
        self.assertEqual(json.loads(saved)["layer"], 3)
        with self.assertRaisesRegex(ValueError, "Studio version"):
            surface.style_snapshot(path)
        self.assertEqual(
            load(path)["root"]["children"][-1]["children"][0]["value"], "Keep"
        )
        for undo in [True, False]:
            for layer in [grouped, editor.ordered, editor.path][:: 1 if undo else -1]:
                reopened = Session(path.parent)
                reopened.save(reopened.review(undo=undo, redo=not undo)["ticket"])
                self.assertEqual(layer.exists(), not undo)
        self.assertEqual(grouped.read_bytes(), saved)
        self.assertEqual(editor.path.read_bytes(), legacy)
        self.assertEqual(path.read_bytes(), source)
        editor.ordered.write_bytes(previous + b" ")
        with self.assertRaisesRegex(ValueError, "fallback"):
            load(path)
        with self.assertRaisesRegex(ValueError, "fallback"):
            Session(path.parent).review()
        editor.ordered.write_bytes(previous)
        children = model["root"]["children"]
        children[0]["children"].append(children.pop())
        save(model, path)
        with self.assertWarnsRegex(UserWarning, "Group changes ignored"):
            self.assertEqual(load(path)["root"], model["root"])
        reopened = Session(path.parent)
        view = reopened.review()
        self.assertEqual(view["repair"], {"placements": ["notes"], "orders": []})
        with self.assertRaisesRegex(ValueError, "Reset placements"):
            reopened.review(view["style"])

    @unittest.skipUnless(
        hasattr(surface, "child_orders"), "requires ordered surface core"
    )
    def test_child_order_history_and_changed_membership(self):
        path = self.session.source
        model = load(path)
        children = model["root"]["children"]
        children.extend([node("text", value="Pinned"), node("column", key="notes")])
        save(model, path)
        original = path.read_bytes()
        session = Session(path.parent)
        view = session.review()
        self.assertEqual(view["childOrders"], {"@root": ["stats", "notes"]})
        style = dict(view["style"], orders={"@root": ["notes", "stats"]})
        review = session.review(style)
        self.assertIn('"orders"', review["diff"])
        self.assertFalse(session.ordered.exists())
        session.save(review["ticket"])
        self.assertEqual(load(path)["root"]["children"][0]["key"], "notes")
        second = Session(path.parent)
        second.save(second.review(undo=True)["ticket"])
        self.assertFalse(second.ordered.exists())
        second.save(second.review(redo=True)["ticket"])
        self.assertEqual(path.read_bytes(), original)
        children.append(node("row", key="extra"))
        save(model, path)
        with self.assertWarnsRegex(UserWarning, "source order"):
            self.assertEqual(load(path), model)
        third = Session(path.parent)
        view = third.review()
        self.assertEqual(view["staleOrders"], ["@root"])
        self.assertEqual(view["model"], model)
        with self.assertRaisesRegex(ValueError, "Reset order"):
            third.review(view["style"])
        view["style"].pop("orders")
        third.save(third.review(view["style"])["ticket"])
        self.assertEqual(load(path), model)

    @unittest.skipUnless(
        hasattr(surface, "style_snapshot"), "requires ordered surface core"
    )
    def test_preserve_original_style_and_refuse_fallback_changes(self):
        path = self.session.source
        model = load(path)
        model["root"]["children"].append(node("column", key="more"))
        save(model, path)
        prior = b'{ "tokens": {"gap":"3px"}, "version":"hug.surface/1"}\r\n'
        self.session.path.write_bytes(prior)
        editor = Session(path.parent)
        style = dict(editor.review()["style"], orders={"@root": ["more", "stats"]})
        review = editor.review(style)
        self.assertEqual(review["styleFile"], "surface.style.2.json")
        self.assertTrue(
            review["diff"].startswith("--- /dev/null\n+++ surface.style.2.json\n")
        )
        self.assertIn('+    "gap": "3px"', review["diff"])
        editor.save(review["ticket"])
        self.assertEqual(editor.path.read_bytes(), prior)
        saved = editor.ordered.read_bytes()
        undo = editor.review(undo=True)
        self.assertTrue(
            undo["diff"].startswith("--- surface.style.2.json\n+++ /dev/null\n")
        )
        self.assertEqual(undo["styleFile"], "surface.style.2.json")
        ticket = undo["ticket"]
        editor.path.write_bytes(prior + b" ")
        with self.assertRaisesRegex(ValueError, "fallback"):
            editor.save(ticket)
        with self.assertRaisesRegex(ValueError, "fallback"):
            load(path)
        self.assertEqual(editor.ordered.read_bytes(), saved)
        editor.path.write_bytes(prior)
        restored = Session(path.parent)
        restored.save(restored.review(undo=True)["ticket"])
        self.assertFalse(editor.ordered.exists())
        self.assertEqual(editor.path.read_bytes(), prior)
        restored.save(restored.review(redo=True)["ticket"])
        self.assertEqual(editor.ordered.read_bytes(), saved)
        self.assertEqual(load(path)["tokens"]["gap"], "3px")

    @unittest.skipUnless(
        hasattr(surface, "style_snapshot"), "requires ordered surface core"
    )
    def test_other_session_undo_during_preflight_invalidates_review(self):
        path = self.session.source
        model = load(path)
        model["root"]["children"].append(node("column", key="more"))
        save(model, path)
        writer = Session(path.parent)
        style = dict(writer.review()["style"], orders={"@root": ["more", "stats"]})
        writer.save(writer.review(style)["ticket"])
        editor = Session(path.parent)
        change = editor.review(dict(style, tokens={"gap": "11px"}))
        ticket = writer.review(undo=True)["ticket"]
        undone = False
        is_link = Path.is_symlink

        def after_type_check(check):
            def checked(file):
                nonlocal undone
                result = check(file)
                if file == editor.ordered and not undone:
                    undone = True
                    writer.save(ticket)
                return result

            return checked

        with (
            # is_symlink can itself call lstat. The fixture is a regular
            # file and must survive until the successful file type check.
            patch.object(
                Path,
                "is_symlink",
                lambda p: False if p == editor.ordered else is_link(p),
            ),
            patch.object(Path, "is_file", after_type_check(Path.is_file)),
            patch.object(Path, "lstat", after_type_check(Path.lstat)),
            self.assertRaisesRegex(ValueError, "Files changed"),
        ):
            editor.review()
        self.assertTrue(undone)
        with self.assertRaisesRegex(ValueError, "Review"):
            editor.save(change["ticket"])
        self.assertFalse(editor.ordered.exists())

    def test_restart_redo_exact_bytes_and_branch(self):
        path = self.session.path
        original = b'{ "version": "hug.surface/1", "tokens": {} }\r\n'
        path.write_bytes(original)
        self.session = Session(path.parent)
        self.call = self.session.request
        self.save_gap(10)
        edited = path.read_bytes()
        restored = Session(path.parent)
        undo = restored.request("surface_undo")
        self.assertEqual(path.read_bytes(), edited)
        self.assertIn("10px", undo["diff"])
        restored.save(undo["ticket"])
        self.assertEqual(path.read_bytes(), original)
        reopened = Session(path.parent)
        self.assertTrue(reopened.review()["redo"])
        pending = reopened.request("surface_redo")
        self.assertEqual(path.read_bytes(), original)
        reopened.request("surface_reset")
        with self.assertRaisesRegex(ValueError, "Review"):
            reopened.save(pending["ticket"])
        reopened.save(reopened.review(redo=True)["ticket"])
        self.assertEqual(path.read_bytes(), edited)
        reopened.save(reopened.review(undo=True)["ticket"])
        self.call = reopened.request
        self.assertFalse(self.save_gap(14)["redo"])
        with self.assertRaisesRegex(ValueError, "Nothing to redo"):
            Session(path.parent).review(redo=True)

    def test_stale_cursor_and_failed_write(self):
        path = self.session.path
        other = Session(path.parent)
        pending = other.review({"version": VERSION, "tokens": {"gap": "1px"}})
        self.save_gap(2)
        first = path.read_bytes()
        with (
            patch.object(Path, "unlink", side_effect=PermissionError),
            self.assertRaisesRegex(StudioError, "permissions"),
        ):
            self.call("surface_save", ticket=self.call("surface_undo")["ticket"])
        self.assertEqual(first, path.read_bytes())
        self.assertTrue(Session(path.parent).review()["undo"])
        self.session.save(self.session.review(undo=True)["ticket"])
        self.assertFalse(path.exists())
        with self.assertRaisesRegex(ValueError, "History changed"):
            other.save(pending["ticket"])
        self.assertFalse(path.exists())
        self.assertTrue(Session(path.parent).review()["redo"])

    def test_external_change_detaches_and_no_draft_is_recorded(self):
        path = self.session.path
        database = self.session.history.path
        self.session.review({"version": VERSION, "tokens": {"gap": "143px"}})
        self.assertFalse(database.exists())
        self.save_gap(11)
        self.assertTrue(database.exists())
        self.assertNotIn(b"143px", database.read_bytes())
        self.assertNotIn(b"Structure", database.read_bytes())
        self.assertEqual(
            {p.name for p in path.parent.iterdir()},
            {"surface.json", "surface.style.json"},
        )
        path.write_bytes(path.read_bytes() + b"\n")
        review = Session(path.parent).review()
        self.assertFalse(review["undo"] or review["redo"])
        self.assertIn("detached", review["warning"])
        self.session.source.write_bytes(self.session.source.read_bytes() + b" ")
        self.assertFalse(Session(path.parent).review()["undo"])

    def test_history_limit_and_ephemeral_mode(self):
        root = self.session.path.parent
        for number in range(22):
            self.save_gap(number)
        reopened = Session(root)
        for _ in range(20):
            reopened.save(reopened.review(undo=True)["ticket"])
        result = reopened.review()
        self.assertFalse(result["undo"])
        self.assertEqual(result["style"]["tokens"]["gap"], "1px")
        with patch.dict(os.environ, HUG_STUDIO_HISTORY="off"):
            self.session = Session(root)
            self.call = self.session.request
            self.assertFalse(self.session.review()["redo"])
            self.assertTrue(self.save_gap(25)["undo"])
            self.assertFalse(Session(root).review()["undo"])

    def test_first_save_without_private_storage_still_saves_once(self):
        path = self.session.path
        with (
            patch.object(Path, "mkdir", side_effect=PermissionError),
            patch.object(self.session, "write", wraps=self.session.write) as write,
        ):
            result = self.save_gap(11)
            write.assert_called_once()
        self.assertIn("history unavailable", result["warning"])
        self.assertTrue(result["undo"])
        self.assertEqual(load(self.session.source)["tokens"]["gap"], "11px")
        self.session.save(self.session.review(undo=True)["ticket"])
        self.assertFalse(path.exists())

    def test_no_home_with_or_without_explicit_opt_out(self):
        root = self.session.path.parent
        with patch.object(Path, "home", side_effect=RuntimeError) as home:
            with patch.dict(os.environ, HUG_STUDIO_HISTORY="off"):
                self.call = Session(root).request
                home.assert_not_called()
                self.assertTrue(self.save_gap(6)["undo"])
            self.call = Session(root).request
            self.assertIn("unavailable", self.save_gap(7)["warning"])

    def test_refused_first_save_rolls_back_and_history_recovers(self):
        path = self.session.path
        with patch.object(self.session, "write", side_effect=PermissionError) as write:
            with self.assertRaisesRegex(StudioError, "permissions"):
                self.save_gap(5)
            write.assert_called_once()
        self.assertFalse(path.exists())
        self.call = Session(path.parent).request
        self.assertEqual(self.save_gap(6)["warning"], "")
        self.assertTrue(Session(path.parent).review()["undo"])

    def test_recover_hot_journal_after_writer_exit(self):
        root = self.session.path.parent
        home = Path.home()
        # Commit a larger history than SQLite's page cache and stop between
        # the style write and the database commit. No editor or project runs.
        code = """
import os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from hug_studio.surface_history import History
source = Path("surface.json")
path = Path("surface.style.json")
history = History(source, (source.read_bytes(),None))
for i in range(8):
    data = bytes([65+i]) * 400_000
    history.commit(data,0,lambda: path.write_bytes(data))
def stop():
    path.write_bytes(b'{"version":"hug.surface/1","tokens":{}}')
    os._exit(17)
history.commit(b'{"version":"hug.surface/1","tokens":{}}',0,stop)
"""
        import hug_studio

        result = subprocess.run(
            [
                sys.executable,
                "-IB",
                "-c",
                code,
                str(Path(hug_studio.__file__).parents[1]),
            ],
            check=False,
            cwd=root,
            env={**os.environ, "HOME": str(home), "USERPROFILE": str(home)},
            timeout=30,
        )
        self.assertEqual(result.returncode, 17)
        journal = Path(str(self.session.history.path) + "-journal")
        self.assertTrue(journal.exists())
        recovered = Session(root)
        self.assertIn("detached", recovered.review()["warning"])
        self.assertFalse(recovered.review()["undo"])
        self.call = recovered.request
        self.assertEqual(self.save_gap(8)["warning"], "")
        reopened = Session(root)
        self.assertTrue(reopened.review()["undo"])
        reopened.save(reopened.review(undo=True)["ticket"])
        self.assertEqual(
            reopened.path.read_bytes(), b'{"version":"hug.surface/1","tokens":{}}'
        )

    def test_deleted_redo_content_is_not_in_the_history_database(self):
        self.save_gap(5)
        self.save_gap(789)
        self.session.save(self.session.review(undo=True)["ticket"])
        self.save_gap(8)
        self.assertNotIn(b"789px", self.session.history.path.read_bytes())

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

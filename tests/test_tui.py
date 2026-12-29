"""Exercise the installed terminal host without accessing a live project."""

import curses
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from hug.tui import Application, Screen, clean, form_inputs


class TerminalTests(unittest.TestCase):
    def setUp(self):
        self.reader = {
            "kind": "table",
            "columns": ["Quantity"],
            "refresh": "record",
            "title": "History",
            "id": "history",
        }
        self.form = {
            "kind": "form",
            "title": "Record",
            "button": "Record",
            "id": "record",
            "fields": [],
            "clear_on_success": ["note"],
        }
        self.events = []
        self.screen = Mock()
        self.key = (None, "record")
        self.reply = {"result": "Saved"}
        self.app = Application(self)
        self.values = {"note": "007", "quantity": "12"}

    def respond(self, data):
        self.events.append(data["action"])
        if data["action"] == "open":
            return {"root": {"kind": "column", "children": [self.form, self.reader]}}
        if data["action"] == "read":
            return {"error": "Read failed"} if "submit" in self.events else {"rows": []}
        self.assertEqual(data["values"]["note"], "007")
        return self.reply

    def test_result_label_and_hint_follow_the_visible_success(self):
        self.form.update(result_label="Shelf <A>", result_hint="Count by color")
        self.app.initial = False
        for response in (
            {},
            {"error": "No inventory"},
            {"result": ""},
            {"result": "Two jars"},
            {"records": {"columns": ["Jar"], "rows": []}},
        ):
            with self.subTest(response=response):
                self.app.results[self.key] = response
                self.screen.reset_mock()
                self.app.form(self.screen, self.form)
                shown = "result" in response or "records" in response
                self.assertEqual(
                    self.screen.method_calls.count(call.line("Shelf <A>")), int(shown)
                )
                self.assertEqual(
                    self.screen.method_calls.count(call.paragraph("Count by color")),
                    int(shown),
                )

    def test_initial_result_focus_does_not_duplicate_heading(self):
        self.app.initial = True
        self.screen.rows = []
        self.form.update(initial_result=True, result_label="Saved count")
        self.app.results[self.key] = self.reply
        self.app.form(self.screen, self.form)
        self.screen.line.assert_called_once_with("Saved count")
        self.screen.paragraph.assert_called_once_with("Saved")

    def test_defaults_do_not_fill_required_fields_or_change_row_drafts(self):
        note = {
            "name": "note",
            "kind": "str",
            "required": False,
            "nullable": True,
            "default": None,
        }
        fields = [
            note,
            dict(note, name="required_note", required=True),
            dict(note, name="label", default="standard"),
            {"name": "active", "kind": "bool", "required": False, "default": True},
        ]
        draft = {"rows": [{}, {"active": False, "note": "", "label": None}]}
        inputs = form_inputs(
            [{"name": "rows", "kind": "records", "item_fields": fields}], draft
        )
        self.assertEqual(inputs["rows"][0], {"note": None, "active": True})
        self.assertEqual(
            inputs["rows"][1], {"active": False, "note": "", "label": None}
        )
        self.assertEqual(draft["rows"][0], {})

    def test_failed_refresh_never_replays_a_write(self):
        self.app.render(self.screen)
        self.app.render(self.screen)
        self.assertEqual(self.events, ["open", "read"])
        self.app.submit(self.screen, self.form, self.key, self.values)
        self.assertEqual(self.values, {"quantity": "12"})
        self.assertIn("Saved", self.screen.message)
        self.app.read(self.reader)
        self.assertEqual(self.events, ["open", "read", "submit", "read", "read"])

    def test_denial_and_invalid_input_retain_drafts(self):
        self.form["confirmation"] = "Continue?"
        self.screen.confirm.return_value = False
        self.app.submit(self.screen, self.form, self.key, self.values)
        self.assertEqual(self.events, ["open", "read"])
        self.screen.confirm.return_value = True
        self.reply = {"error": "Invalid", "errors": {"note": "Check note"}}
        self.app.submit(self.screen, self.form, self.key, self.values)
        self.assertEqual(self.values["note"], "007")
        self.assertEqual(self.events, ["open", "read", "submit"])

    def test_nonterminal_refused_before_import(self):
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root) / "opened"
            (Path(root) / "file.py").write_text(
                "from pathlib import Path\nPath('opened').touch()\ndef hello(name: str): return name\n"
            )
            cmd = Path(sys.executable).with_name("hug")
            result = subprocess.run(
                [cmd, "tui", "file.py"],
                cwd=root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                timeout=8,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"interactive terminal", result.stderr)
            self.assertFalse(marker.exists())

    def test_terminal_control_characters_are_inert(self):
        self.assertEqual(clean("Hi\x1b[2J\n"), "Hi [2J ")

    def test_reference_picker_and_replace_draft(self):
        s = self.screen
        s.ask.return_value = "paint"
        key = ("/", "save")
        values = {}
        with (
            patch.object(
                self.app,
                "request",
                return_value={
                    "items": [
                        {"id": "1", "label": "Paint"},
                        {"id": "2", "label": "Paint"},
                    ]
                },
            ) as request,
            patch("hug.tui.menu", return_value=1),
        ):
            self.app.choose_reference(
                s, key, {"name": "project", "label": "Project"}, values
            )
            self.assertEqual(values, {"project": "2"})
            request.assert_called_once_with(
                "lookup", id="save", field="project", query="paint"
            )
        binding = {
            "id": "record",
            "identity": "entry",
            "revision": "revision",
            "fields": {"entry": 0, "revision": 1, "note": 2},
        }
        self.app.select_row(s, binding, ["1", "2", "first"])
        s.confirm.return_value = False
        self.app.select_row(s, binding, ["3", "4", "second"])
        self.assertEqual(
            self.app.drafts[self.key], {"entry": "1", "revision": "2", "note": "first"}
        )
        self.assertEqual(self.events, ["open", "read"])

    def test_projection_before_search_and_chart(self):
        from hug.tui import appearance, metrics, projection

        node = {
            "field_names": ["label", "amount"],
            "presentation": {
                "shared": {"fields": ["label", "amount"]},
                "narrow": {"fields": ["amount"]},
            },
        }
        self.assertEqual(
            projection(node, 40, ["Label", "Amount"], [["Hidden", "0"]]),
            (["Amount"], [["0"]]),
        )
        self.assertEqual(list(metrics([["0", "NaN"], ["1", "2"]])), [(0, [0, 1])])
        layers = [
            {
                "rules": {
                    "native": {"accent": "#ffeedd"},
                    "terminal": {"accent": "#ffffff"},
                    "terminal+narrow": {"accent": "#0088bb"},
                }
            }
        ]
        self.assertEqual(appearance(layers, 59)["accent"], "#0088bb")
        self.assertEqual(appearance(layers, 60)["accent"], "#ffffff")

    def test_file_selection_has_limit_and_no_leaf_links(self):
        from hug.tui import selected_bytes

        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "file"
            file.write_bytes(b"abc")
            self.assertEqual(selected_bytes(file, 3), {"base64": "YWJj"})
            with self.assertRaises(ValueError):
                selected_bytes(file, 2)
            link = file.with_name("alias")
            link.symlink_to(file)
            with self.assertRaises(OSError):
                selected_bytes(link, 4)

    def test_review_changed_before_import(self):
        from hug._app_session import Unsupported, select

        from hug._flutter_project import catalog

        with tempfile.TemporaryDirectory() as folder:
            previous = Path.cwd()
            try:
                os.chdir(folder)
                app = Path("app.py")
                app.write_text(
                    "import hug\nfrom pathlib import Path\nPath('started').touch()\n@hug.page('/')\ndef home():return hug.text('Home')\n"
                )
                revision = catalog("app")["module_review"]
                select("app.py", reviewed=revision)
                Path("hug.layout.toml").write_text(
                    '[appearance."app.py:home"]\nversion = 1\nrules = { terminal = { emphasis = "bold" } }\n'
                )
                with self.assertRaises(Unsupported):
                    select("app.py", reviewed=revision)
                revision = catalog("app")["module_review"]
                app.write_text(app.read_text() + "# newer\n")
                with self.assertRaises(Unsupported):
                    select("app.py", reviewed=revision)
                self.assertFalse(Path("started").exists())
            finally:
                os.chdir(previous)


class PointerTests(unittest.TestCase):
    def setUp(self):
        self.window = Mock()
        self.window.getmaxyx.return_value = (24, 84)
        for name in (
            "has_colors",
            "mouseinterval",
            "mousemask",
            "set_escdelay",
            "curs_set",
        ):
            self.enterContext(patch("hug.tui.curses." + name, return_value=False))
        self.screen = Screen(self.window)

    def test_menu_routes_once_without_submitting(self):
        session = Mock()
        page = {
            "root": {"kind": "heading", "text": "Example"},
            "navigation": {
                "route": "/",
                "view": "first",
                "menu": [
                    {"path": "/", "text": "Home"},
                    {"path": "/notes", "text": "Notes"},
                ],
            },
        }
        session.respond.return_value = page
        app = Application(session)
        self.window.get_wch.side_effect = [
            curses.KEY_MOUSE,
            curses.KEY_MOUSE,
            curses.KEY_MOUSE,
            "q",
        ]
        with patch(
            "hug.tui.mouse", side_effect=[("click", 10, 1), ("click", 60, 1), None]
        ):
            self.screen.loop(app)
        self.assertEqual(session.respond.call_count, 2)
        session.respond.assert_called_with(
            {"action": "navigate", "path": "/notes", "view": "first"}
        )

    def test_wrapped_tabs_rebuild_targets_and_keep_keyboard_shortcuts(self):
        app = Mock(title="Clock")

        def render(screen):
            screen.tabs(["Home", "Journal", "Today", "Activities"], 0, app.change)
            screen.button("Save", app.save)

        app.render.side_effect = render
        self.window.getmaxyx.side_effect = [(24, 84)] + [(17, 44)] * 4
        self.window.get_wch.side_effect = [
            curses.KEY_RESIZE,
            curses.KEY_MOUSE,
            curses.KEY_RIGHT,
            "3",
            "q",
        ]
        with patch("hug.tui.mouse", return_value=("click", 32, 2)):
            self.screen.loop(app)
        self.assertEqual(app.change.call_args_list, [call(3), call(1), call(2)])
        app.save.assert_not_called()

    def test_modal_owns_clicks_and_requires_explicit_confirmation(self):
        self.window.get_wch.side_effect = [
            curses.KEY_MOUSE,
            "\n",
            "y",
            "e",
            "s",
            "\n",
            curses.KEY_MOUSE,
        ]
        with patch("hug.tui.mouse", side_effect=[("click", 7, 1), ("click", 63, 15)]):
            self.assertFalse(self.screen.confirm("Save?"))
            self.assertTrue(self.screen.confirm("Save?"))
            self.assertTrue(self.screen.confirm("Save?"))

    def test_library_checkbox_needs_explicit_acceptance(self):
        self.window.get_wch.side_effect = [
            "\n",
            " ",
            "\x1b",
            *"yes\n",
            " ",
            curses.KEY_RESIZE,
            *"yes\n",
            curses.KEY_MOUSE,
            curses.KEY_MOUSE,
        ]
        self.assertIsNone(self.screen.confirm_library("Run?"))
        self.assertIsNone(self.screen.confirm_library("Run?"))
        self.assertEqual(self.screen.confirm_library("Run?"), "session")
        self.assertEqual(self.screen.confirm_library("Run?"), "once")
        with patch("hug.tui.mouse", side_effect=[("click", 18, 10), ("click", 63, 16)]):
            self.assertEqual(self.screen.confirm_library("Run?"), "once")

    def test_review_paging_does_not_accept_or_skip_the_last_line(self):
        self.window.getmaxyx.return_value = (12, 38)
        rows = [f"step {i:02}" for i in range(16)]
        self.window.get_wch.side_effect = [
            curses.KEY_NPAGE,
            curses.KEY_END,
            curses.KEY_PPAGE,
            curses.KEY_HOME,
            " ",
            "a",
            "\x1b",
        ]
        self.assertIsNone(self.screen.dialog("Review", rows, "Choose file", info=True))
        frames = [
            args.args[2].strip()
            for args in self.window.addstr.call_args_list
            if args.args[0] == 3 and "step" in args.args[2]
        ]
        self.assertEqual(frames, [rows[i] for i in (0, 4, 12, 8, 0, 0, 0)])
        self.window.get_wch.side_effect = ["\r"]
        self.assertTrue(self.screen.dialog("Review", rows, "Choose file", info=True))

    def test_review_wraps_wide_input_in_terminal_cells(self):
        self.window.getmaxyx.return_value = (14, 30)
        self.window.get_wch.side_effect = ["\r"]
        text = "日" * 19 + "本"
        self.screen.dialog("Review", [text], "Choose file", info=True)
        chunks = [
            args.args[2].strip()
            for args in self.window.addstr.call_args_list
            if "日" in args.args[2]
        ]
        self.assertEqual("".join(chunks), text)

    def test_masked_dialog_cancel_never_draws_secret(self):
        self.window.get_wch.side_effect = ["x", "y", "z", curses.KEY_MOUSE]
        with patch("hug.tui.mouse", return_value=("click", 17, 15)):
            self.assertIsNone(self.screen.ask("Code", secret=True))
        self.assertNotIn("xyz", str(self.window.addstr.call_args_list))


if __name__ == "__main__":
    unittest.main()

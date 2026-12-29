"""Drafts and explicitly copied results stay local to one terminal window."""

import unittest
from unittest.mock import Mock, patch

from hug._explorer import Explorer
from hug._tui_explorer import Library


class TerminalExplorer(unittest.TestCase):
    def test_root_lookup_opens_a_fresh_declaration_only(self):
        view = Library(Explorer())
        screen = Mock(index=3, top=0, rows=[])
        view.query = "isleap"
        view.render(screen)
        screen.button.assert_any_call(
            "calendar.isleap", view.lookup, screen, "calendar", "isleap"
        )
        view.lookup(screen, "calendar", "isleap")
        self.assertEqual(view.title, "calendar.isleap")
        self.assertEqual(view.reply, {})
        view.back(screen)
        self.assertEqual(view.title, "calendar")
        view.back(screen)
        self.assertIsNone(view.module)
        self.assertEqual(view.query, "isleap")
        view.lookup(screen, "calendar", "obsolete")
        self.assertIsNone(view.symbol)
        self.assertIn("No declaration", view.notice)
        screen.confirm.assert_not_called()

    def test_partial_and_exact_dotted_queries_select_without_running(self):
        view = Library(Explorer())
        screen = Mock(index=0, top=0, rows=[])
        for key in "math.sqrt":
            view.key(screen, key)
            screen.button.reset_mock()
            view.render(screen)
            if view.query in ("math.sq", "math.sqrt"):
                screen.button.assert_any_call(
                    "math.sqrt", view.lookup, screen, "math", "sqrt"
                )
        self.assertIsNone(view.module)
        screen.confirm.assert_not_called()
        screen.ask.assert_not_called()

    def test_blank_optional_text_uses_default_even_when_pasted(self):
        view = Library(Explorer("difflib.unified_diff"))
        screen = Mock()
        screen.confirm.return_value = True
        fields = view.symbol["parameters"]
        index = next(i for i, field in enumerate(fields) if field["name"] == "lineterm")
        view.values = {"a": '["a"]', "b": '["b"]', "lineterm": "x"}
        screen.ask.return_value = ""
        view.edit(screen, fields[index])
        self.assertNotIn("lineterm", view.values)
        view.last = ("empty", {"result": ""})
        screen.choose.return_value = index
        view.use_last(screen)
        view.run(screen)
        self.assertEqual(view.reply["result"][0], "--- \n")

    def test_receiver_and_recent(self):
        view = Library(Explorer("datetime.date"))
        screen = Mock()
        screen.confirm.return_value = True
        view.values = {"year": "2024", "month": "2", "day": "29"}
        view.run(screen)
        self.assertEqual(view.reply["result"], "2024-02-29")
        screen.choose.side_effect = lambda _, items: items.index("date.isoformat")
        view.methods(screen)
        self.assertEqual(view.title, "datetime.date.isoformat")
        self.assertEqual(view.values["new.day"], "29")
        self.assertEqual(view.reply, {})
        view.run(screen)
        self.assertEqual(view.reply["result"], "2024-02-29")
        screen.choose.side_effect = lambda _, items: items.index("datetime.date")
        view.reopen(screen)
        self.assertEqual(view.title, "datetime.date")
        self.assertEqual(view.values, {})
        self.assertEqual(view.reply, {})
        screen.confirm.assert_not_called()

    def test_external_approval_is_scoped_to_this_review_and_callable(self):
        explorer = Mock()
        explorer.request.side_effect = [
            {
                "module": "sample",
                "symbol": "sqrt",
                "external": True,
                "modules": [{"name": "sample", "available": True, "reason": ""}],
            },
            {
                "name": "sample",
                "origin": "sample.py",
                "revision": "one",
                "symbols": [{"name": "sqrt"}],
            },
            *[{"result": 3, "truncated": False}] * 3,
        ]
        view = Library(explorer)
        screen = Mock()
        screen.confirm_library.side_effect = [
            None,
            "once",
            "session",
            None,
            None,
            None,
            None,
        ]
        view.run(screen)
        self.assertEqual(explorer.request.call_count, 2)
        view.run(screen)
        self.assertEqual(view.reply["result"], 3)
        self.assertTrue(explorer.request.call_args.args[0]["trust"])
        view.run(screen)
        view.run(screen)
        self.assertEqual(explorer.request.call_count, 5)
        self.assertEqual(screen.confirm_library.call_count, 3)
        for key, other in (("revision", "two"), ("origin", "other.py")):
            with patch.dict(view.module, {key: other}):
                view.run(screen)
        with patch.dict(view.symbol, {"name": "another"}):
            view.run(screen)
        view.forget_approval(screen)
        view.run(screen)
        self.assertEqual(explorer.request.call_count, 5)
        self.assertEqual(screen.confirm_library.call_count, 7)

    def test_copy_requires_confirmation(self):
        view = Library(Explorer("math.sqrt"))
        screen = Mock()
        screen.confirm.return_value = True
        screen.choose.return_value = 0
        view.values = {"x": "81"}
        view.run(screen)
        screen.confirm.return_value = False
        view.use_last(screen)
        self.assertEqual(view.values, {"x": "81"})
        screen.confirm.return_value = True
        view.use_last(screen)
        self.assertEqual(view.values, {"x": "9.0"})
        self.assertEqual(view.reply, {})
        view.run(screen)
        self.assertEqual(view.reply["result"], 3)

    def test_receiver_path_selection_never_replays_and_can_be_forgotten(self):
        view = Library(Explorer("builtins.list.sort"))
        screen = Mock()
        screen.confirm.return_value = True
        view.values = {"new.iterable": "[2,1]"}
        view.run(screen)
        # Choose the receiver from the return envelope, then the whole list.
        screen.choose.side_effect = [2, 1, 2, 0, 0]
        view.use_last(screen)
        self.assertEqual(view.values["new.iterable"], "[1, 2]")
        screen.confirm.assert_called_once()
        self.assertIn('["receiver"]', screen.choose.call_args.args[0])
        view.forget(screen)
        self.assertIsNone(view.last)
        self.assertEqual(view.values["new.iterable"], "[1, 2]")

    def test_explicit_decoded_bytes_and_incomplete_result(self):
        view = Library(Explorer("base64.b64encode"))
        screen = Mock()
        screen.confirm.return_value = True
        view.values = {"s": "hello"}
        view.run(screen)
        screen.choose.side_effect = [None, 2, 0]
        view.use_last(screen)
        self.assertEqual(view.values, {"s": "hello"})
        view.use_last(screen)
        self.assertEqual(view.values, {"s": "aGVsbG8="})
        view.values = {"s": "x" * 1025}
        view.run(screen)
        self.assertTrue(view.reply["truncated"])
        self.assertIsNone(view.last)

    def test_iterator_preview_opens_a_fresh_draft_without_calling(self):
        from hug._workspace import Workspace

        view = Library(Explorer("itertools.count"))
        self.addCleanup(view.close)
        s = Mock(rows=[])
        s.choose.return_value = 1
        view.variant(s)
        view.values = {"start": "7", "step": "3"}
        view.run(s)
        self.assertIsNone(view.last)
        self.assertEqual(view.reply["result"], list(range(7, 157, 3)))
        workspace = Workspace()
        with (
            patch.object(view.explorer, "request") as replay,
            patch("hug._workspace.Workspace", return_value=workspace),
            patch.object(workspace, "request", wraps=workspace.request) as request,
            patch("hug.tui.Screen"),
        ):
            view.render(s)
            self.assertIsNone(view.objects)
            view.open_objects(s)
            replay.assert_not_called()
            request.assert_called_once()
            self.assertEqual(request.call_args.args[0]["op"], "describe")
            self.assertEqual(view.objects.draft, view.values)
            self.assertIsNot(view.objects.draft, view.values)
            self.assertFalse(view.objects.objects)

    def test_iterator_guidance_requires_the_flag_and_objects_shortcut(self):
        view = Library(Explorer("datetime.date"))
        s = Mock(rows=[])
        s.choose.side_effect = lambda _, items: items.index("date.isoformat")
        view.methods(s)
        view.show_result = True
        view.reply = {"truncated": True, "display": "sample", "result": []}
        view.render(s)
        self.assertNotIn("cannot continue", str(s.paragraph.call_args_list))
        s.reset_mock()
        view.reply["iterator_preview"] = True
        view.render(s)
        lines = [call.args[0] for call in s.paragraph.call_args_list]
        self.assertIn("cannot continue", lines[lines.index("sample") - 1])
        self.assertNotIn("[w] Objects", " ".join(lines))

    def test_method_back_restores_constructor_draft_without_calling(self):
        view = Library(Explorer("datetime.date"))
        s = Mock()
        values = {"year": "2024", "month": "2", "day": "29"}
        view.values = values.copy()
        s.choose.side_effect = lambda _, items: items.index("date.isoformat")
        with patch.object(view.explorer, "request") as request:
            view.methods(s)
            view.values["new.year"] = "2028"
            view.back(s)
            self.assertEqual(view.title, "datetime.date")
            self.assertEqual(view.values, values)
            self.assertEqual(view.reply, {})
            self.assertTrue(view.focus)
            view.back(s)
            self.assertEqual(view.title, "datetime")
            self.assertFalse(view.values)
            request.assert_not_called()

    def test_error_offers_input_repair_and_forget_removes_the_visible_result(self):
        view = Library(Explorer("math.sqrt"))
        s = Mock(rows=[])
        view.values = {"x": "-1"}
        view.run(s)
        with patch.object(view.explorer, "request") as request:
            view.render(s)
            commands = {c.args[0]: c.args[2] for c in s.shortcut.call_args_list}
            commands["e"]()
            self.assertTrue(view.focus)
            self.assertEqual(view.values, {"x": "-1"})
            self.assertIn("error", view.reply)
            request.assert_not_called()
        view.set_value(view.symbol["parameters"][0], "144")
        view.run(s)
        self.assertEqual(view.reply["result"], 12)
        view.forget(s)
        self.assertIsNone(view.last)
        self.assertEqual(view.reply, {})
        self.assertEqual(view.values, {"x": "144"})

    def test_cancel_starter_review_returns_without_a_create_prompt(self):
        view = Library(Explorer())
        s = Mock()
        s.dialog.return_value = None
        with patch("hug._launcher.Launcher.respond") as respond:
            respond.return_value = {"file": "demo.py", "create": "pass", "review": "r"}
            view.projects(s, True)
            s.confirm.assert_not_called()
            respond.assert_called_once_with({"action": "launcher"})
            s.dialog.return_value = True
            s.confirm.return_value = False
            view.projects(s, True)
            s.confirm.assert_called_once()
            self.assertEqual(respond.call_count, 2)

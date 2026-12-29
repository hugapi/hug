"""Keyboard consent on short Objects screens."""

import curses
import unittest
from unittest.mock import Mock, patch

from hug._tui_objects import Objects
from hug.tui import Screen, _review_rows, width


class SmallReview(unittest.TestCase):
    def setUp(self):
        self.win = Mock()
        self.win.getmaxyx.return_value = (12, 38)
        for name in (
            "has_colors",
            "mouseinterval",
            "mousemask",
            "set_escdelay",
            "curs_set",
        ):
            self.enterContext(patch("hug.tui.curses." + name, return_value=False))
        self.screen = Screen(self.win)
        self.details = [f"Step {i}" for i in range(7)]

    def decide(self, *keys):
        self.win.get_wch.side_effect = keys
        return self.screen.confirm_library("Run sample?", review=self.details)

    def test_normal_dialog_includes_the_inputs_and_reference_advice(self):
        self.win.getmaxyx.return_value = (24, 80)
        self.details = [
            'Inputs · {"s": {"$ref": "sales"}}',
            "Check s: declared str. sales passes through unchanged as list.",
            "Result name · prices",
        ]
        self.assertEqual(self.decide(" ", *"yes\n"), "once")
        rendered = str(self.win.addstr.call_args_list)
        for line in self.details:
            self.assertIn(line, rendered)
        self.assertIn("Type yes or click Confirm", rendered)

    def test_navigation_does_not_carry_or_accept_consent(self):
        self.assertIsNone(self.decide("\n", *" yes\n", curses.KEY_END, "\x1b"))
        self.assertNotIn("Type yes", str(self.win.addstr.call_args_list))
        self.assertIsNone(self.decide(curses.KEY_NPAGE, *"yes", curses.KEY_DOWN, "\n"))
        self.assertIsNone(
            self.decide(
                curses.KEY_DOWN, *" yes", curses.KEY_PPAGE, curses.KEY_NPAGE, "\n"
            )
        )
        self.assertEqual(self.decide(curses.KEY_DOWN, *"yes\n"), "session")
        self.assertEqual(self.decide(curses.KEY_NPAGE, *" yes\n"), "once")
        self.assertEqual(
            self.decide(curses.KEY_DOWN, " ", curses.KEY_UP, curses.KEY_DOWN, *"yes\n"),
            "once",
        )

    def test_resize_restarts_review_clears_answer_and_keeps_once(self):
        def keys():
            yield curses.KEY_DOWN
            yield from " yes"
            self.win.getmaxyx.return_value = (7, 25)
            yield curses.KEY_RESIZE
            yield from "yes\n"
            self.win.getmaxyx.return_value = (12, 38)
            yield curses.KEY_RESIZE
            yield "\n"
            yield curses.KEY_DOWN
            yield from "yes\n"

        self.win.get_wch.side_effect = keys()
        self.assertEqual(
            self.screen.confirm_library("Run sample?", review=self.details), "once"
        )
        output = str(self.win.addstr.call_args_list)
        self.assertIn("Resize terminal", output)
        self.assertGreaterEqual(output.count("1/2"), 2)

    def test_scope_changes_and_pointer_events_never_submit(self):
        with patch("hug.tui.mouse", side_effect=[("down", 1, 2), ("click", 3, 9)]):
            self.assertIsNone(
                self.decide(curses.KEY_MOUSE, *"yes", curses.KEY_MOUSE, "\n")
            )
        self.assertIsNone(self.decide(curses.KEY_DOWN, *"yes \n"))
        self.assertIsNone(self.decide(curses.KEY_DOWN, *"yes!", "\n"))

    def test_reset_after_stale_review_needs_a_new_decision(self):
        worker = Mock()
        view = Objects(worker)
        view.module = "example"
        view.symbol = {"name": "calculate"}
        view.stale = True
        self.win.get_wch.side_effect = ["\n"]
        view.clear(self.screen, "reset")
        self.assertTrue(view.stale)
        worker.request.assert_not_called()
        worker.request.side_effect = [
            {"ok": True, "objects": []},
            {"ok": True, "objects": [], "description": {"revision": "fresh"}},
        ]
        self.win.get_wch.side_effect = [*"yes\n"]
        view.clear(self.screen, "reset")
        self.assertFalse(view.stale)
        self.assertEqual(view.description["revision"], "fresh")
        self.assertEqual(
            [c.args[0]["op"] for c in worker.request.call_args_list],
            ["reset", "describe"],
        )

    def test_one_time_only_call_requires_full_review_and_no_tokens(self):
        worker = Mock()
        worker.request.return_value = {"ok": True, "objects": []}
        view = Objects(worker)
        view.module = "example"
        view.symbol = {"name": "save_note"}
        view.base = {
            "requires_once": True,
            "origin": "folder/" + "界" * 80,
            "revision": "current",
        }
        view.prepare()
        view.args = ["destination.txt"]
        view.kwargs = {"note": "café"}
        view.refs = [{"label": "entry", "token": "opaque"}]
        view.label = "receipt"
        self.win.get_wch.side_effect = [*"yes\n\n", "\x1b"]
        view.run(self.screen)
        worker.request.assert_not_called()
        self.win.get_wch.side_effect = [curses.KEY_NPAGE] * 8 + [*"yes\n"]
        view.run(self.screen)
        output = str(self.win.addstr.call_args_list)
        for part in (
            "example.save_note",
            "change files",
            "One-time approval required",
            "account",
            "Python export",
            "folder/",
            "destination.txt",
            "café",
            "entry",
            "receipt",
            "Once only",
        ):
            self.assertIn(part, output)
        self.assertNotIn("opaque", output)
        self.assertNotIn("session", output)
        worker.request.assert_called_once()
        message = worker.request.call_args.args[0]
        self.assertEqual(message["approval"], "once")
        self.assertEqual(message["args"], ["destination.txt", {"$ref": "opaque"}])

    def test_wrap_preserves_wide_text_spaces_and_visible_control_escapes(self):
        value = "a" * 35 + "長い" * 80 + "  cafe\u0301 " * 16 + "\x1b\nend"
        rows = list(_review_rows([value], 36))
        self.assertTrue(all(width(row) <= 36 for row in rows))
        self.assertEqual("".join(rows), value.replace("\x1b\n", r"\x1b\n"))

    def test_full_size_keeps_checkbox_and_unrelated_dialog_still_refuses(self):
        self.assertIsNone(self.screen.confirm("Do something? " * 12))
        self.assertIn("Enlarge", self.screen.message)
        self.win.getmaxyx.return_value = (24, 80)
        self.assertEqual(self.decide(*" yes\n"), "once")
        self.assertIn(
            "[x] Remember for this session", str(self.win.addstr.call_args_list)
        )

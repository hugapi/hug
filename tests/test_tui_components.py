"""Exercise the installed host entirely through public messages and cell frames."""

import asyncio
import importlib.util
import os
import runpy
import select
import subprocess
import sys
import termios
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from hug.surface.extensions import Extension

from hug import tui, ui


def load(name):
    path = Path(__file__).resolve().parents[1] / "examples" / name
    sys.path.insert(0, str(path))
    try:
        return runpy.run_path(str(path / "app.py"))
    finally:
        sys.path.pop(0)


def labels(view, w=40, h=16):
    return [s.text.strip() for s in view.frame(w, h)]


class Components(unittest.TestCase):
    def setUp(self):
        self.calc = load("composed_calculator")["classic"]

    def open(self, view, options=None, **kwargs):
        app = tui.View(ui.session(view), options, **kwargs)
        self.addCleanup(app.close)
        return app

    def test_keyboard_pointer_resize_isolation(self):
        a = self.open(self.calc)
        b = self.open(self.calc)
        for keys, expected in [
            ("12+3=", "15"),
            ("c8/0=", "Error"),
            ("4+2=", "6"),
            ("c0.1+0.2=", "0.3"),
            ("c200+10%=", "220"),
        ]:
            for key in keys:
                a.key(key)
            for size in [(40, 16), (80, 24), (140, 42)]:
                self.assertIn(expected, labels(a, *size))
                self.assertEqual(len(a.hits), 21)
        self.assertIn("0", labels(b))
        x, y, *_ = next(row for row in b.hits if row[3] == "7")
        b.click(x, y)
        b.click(x, y)
        self.assertIn("7", labels(b))
        self.assertEqual(b.focus, "7")
        b.frame(9, 3)
        self.assertFalse(b.hits)
        self.assertIn(">7<", labels(b, 90, 30))
        b.key("Down")
        self.assertEqual(b.focus, "4")

    def test_find_never_runs_action_and_clock_tick_is_local(self):
        app = self.open(load("household_dial")["home"])
        for key in ["Ctrl+p", *"rd", "Enter"]:
            app.key(key)
        self.assertEqual(app.focus, "Read")
        self.assertEqual(app.root["revision"], 0)
        app.key("Enter")
        with patch("time.monotonic", return_value=app.started + 65):
            self.assertIn("00:01:05", labels(app))
        self.assertEqual(app.root["revision"], 1)
        app.key("F1")
        app.key("q")
        self.assertEqual(app.query, "q")
        app.key("Escape")
        app.key("Home")
        app.key("Enter")
        self.assertIn("Choose a ritual to start", labels(app))

    def test_paste_is_text_even_in_masked_input(self):
        source = """
import curses
from hug.tui import Screen

def ask(window):
    screen=Screen(window)
    assert screen.ask("Note",limit=5)=="a\\nb\\tc"
    assert screen.ask("Token",secret=True)=="synthetic"
    assert screen.ask("Lines")=="one\\ntwo"
curses.wrapper(ask)
"""
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        termios.tcsetwinsize(slave, (24, 80))
        before = termios.tcgetattr(slave)
        with subprocess.Popen(
            [sys.executable, "-I", "-c", source],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            env={"TERM": "xterm-256color", "LC_ALL": "C.UTF-8"},
        ) as child:
            try:
                transcript = b""
                for prompt, data in [
                    (b"Note", b"\x1b[200~abcdef\x1b[201~"),
                    (b"Paste rejected", b"\x1b[200~a\rb\tc\x1b[201~\r"),
                    (b"Masked", b"\x1b[200~synthetic\x1b[201~\r"),
                    (b"Lines", b"one\x1bOStwo\r"),
                ]:
                    deadline = time.monotonic() + 6
                    while prompt not in transcript:
                        self.assertTrue(
                            select.select(
                                [master], [], [], max(0, deadline - time.monotonic())
                            )[0],
                            transcript,
                        )
                        transcript += os.read(master, 65536)
                    os.write(master, data)
                self.assertEqual(child.wait(5), 0)
                self.assertNotIn(b"synthetic", transcript)
                self.assertEqual(termios.tcgetattr(slave), before)
            finally:
                if child.poll() is None:
                    child.kill()

    def test_focus_wins_and_only_handled_input_is_consumed(self):
        app = self.open(self.calc, tui.Options(vim=True, keys={"j": "7"}))
        app.frame(40, 16)
        self.assertIsNone(app.key("s", embedded=True))
        self.assertIsNone(app.key("BackTab", embedded=True))
        for key in "0.1+0.2":
            app.key(key)
        app.key("Enter")
        self.assertIn("0.3", labels(app))
        app.key("c")
        app.key("j")
        self.assertIn("7", labels(app))
        app.key("Right")
        app.key("Left")
        app.key("Enter")
        self.assertIn("77", labels(app))
        app.frame(9, 3)
        self.assertIsNone(app.key("Enter"))
        self.assertIn("77", labels(app))
        app.key("End")
        self.assertIsNone(app.key("Tab", embedded=True))

    def test_one_accepted_revision(self):
        session = ui.session(self.calc)
        self.addCleanup(session.close)
        root = session.respond({"action": "open"})["root"]
        message = {
            "action": "change",
            "session": root["session"],
            "revision": 0,
            "id": "1",
            "payload": {},
        }
        with ThreadPoolExecutor(max_workers=8) as pool:
            replies = list(pool.map(session.respond, [message] * 32))
        self.assertEqual(replies.count({"denied": True}), 31)
        self.assertEqual(session.respond({"action": "open"})["root"]["revision"], 1)

    def test_failure_and_denial_clear_the_screen(self):
        @ui.page("/fail", state=object)
        def failing(state):
            def boom():
                raise RuntimeError("private")

            return ui.button("private", boom, key="boom")

        for revoked in (True, False):
            session = ui.session(failing)
            app = tui.View(session)
            app.frame(80, 24)
            if revoked:
                session.close()
            app.key("Enter")
            self.assertFalse(app.hits)
            self.assertFalse(app.controls)
            self.assertNotIn("private", str(labels(app)))
            self.assertIn("Access ended" if revoked else "Outcome unknown", app.error)

    def test_canvas_and_reset(self):
        canvas = tui.Canvas(3, 1)
        canvas.write(0, 0, "界e\u0301X")
        canvas.write(-1, 0, "escape")
        canvas.write(0, 1, "overflow")
        self.assertEqual([s.text for s in canvas.spans], ["界e\u0301"])
        ascii_app = self.open(self.calc, ascii_only=True)
        self.assertTrue(all(s.isascii() for s in labels(ascii_app)))
        base = tui.Options(title="Desk", keys={"x": "7"})
        a = self.open(self.calc, base.with_changes(border=False))
        a.key("x")
        self.assertIn("7", labels(a))
        b = self.open(self.calc, base.with_changes(keys={}))
        b.key("x")
        self.assertIn("0", labels(b))

    def test_capability_controlled_event_and_disposal(self):
        extension = Extension(
            "test.level", ("tui",), {"x": "int"}, "Fallback", change={"x": "int"}
        )

        @ui.page("/control", state=list)
        def meter(state):
            def change(x):
                state.append(x)

            return ui.column(
                ui.custom(extension, {"x": sum(state)}, key="meter", on_change=change),
                ui.clock(),
            )

        painter = Mock(interval=0.3)
        painter.measure.return_value = 1

        def paint(c, p, focused, now):
            c.write(0, 0, "\x1b[2J" + str(p["x"]))
            c.target(0, 0, 4, "raise")

        painter.paint.side_effect = paint
        painter.key.return_value = {"x": 3}
        self.assertIn("Fallback", labels(self.open(meter)))
        app = self.open(meter, tui.Options(widgets={"test.level": lambda: painter}))
        self.assertIn("[2J0", labels(app))
        app.click(2, 1)
        self.assertIn("[2J3", labels(app))
        self.assertEqual(app.interval, 0.3)
        self.assertTrue(app.key("Left"))
        self.assertTrue(app.key("q"))
        painter.key.return_value = {"x": "bad"}
        self.assertTrue(app.key("+"))
        self.assertIn("Invalid widget event", labels(app))
        self.assertIn("[2J9", labels(app))
        app.close()
        painter.close.assert_called_once()

    @unittest.skipUnless(importlib.util.find_spec("rich"), "optional Rich")
    def test_overlapping_writes(self):
        from hug.terminal_interop import rich_frame

        canvas = tui.Canvas(10, 1)
        canvas.write(0, 0, "##########")
        canvas.write(2, 0, "X")
        app = Mock()
        app.frame.return_value = canvas.spans
        self.assertEqual(rich_frame(app, 10, 1).plain, "##X#######")

    @unittest.skipUnless(importlib.util.find_spec("textual"), "optional Textual")
    def test_embedded(self):
        from hug.terminal_interop import textual_view
        from textual.app import App
        from textual.widgets import Input

        session = ui.session(self.calc)

        class Shell(App):
            BINDINGS = [("s", "record", "Record")]  # noqa: RUF012
            recorded = False

            def action_record(self):
                self.recorded = True

            def compose(self):
                yield textual_view(session)
                yield Input()

        async def run():
            async with Shell().run_test(size=(40, 16)) as pilot:
                await pilot.press("1", "2", "plus", "3", "equals_sign")
                await pilot.pause()
                self.assertIn("15", pilot.app.focused.render().plain)
                await pilot.press("s", "end", "tab")
                await pilot.pause()
                self.assertTrue(pilot.app.recorded)
                self.assertIsInstance(pilot.app.focused, Input)

        asyncio.run(run())
        self.assertEqual(session.respond({"action": "open"}), {"denied": True})


if __name__ == "__main__":
    unittest.main()

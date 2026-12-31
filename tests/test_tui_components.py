"""Exercise the installed host entirely through public messages and cell frames."""

import asyncio
import importlib.util
import runpy
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from hug import tui, ui
from hug.surface.extensions import Extension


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

            return ui.custom(
                extension, {"x": sum(state)}, key="meter", on_change=change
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
        app.close()
        painter.close.assert_called_once()

    @unittest.skipUnless(importlib.util.find_spec("textual"), "optional Textual")
    def test_embedded(self):
        from textual.app import App

        from hug.terminal_interop import textual_view

        session = ui.session(self.calc)

        class Shell(App):
            def compose(self):
                yield textual_view(session)

        async def run():
            async with Shell().run_test(size=(40, 16)) as pilot:
                await pilot.press("1", "2", "plus", "3", "equals_sign")
                await pilot.pause()
                self.assertIn("15", pilot.app.focused.render().plain)

        asyncio.run(run())
        self.assertEqual(session.respond({"action": "open"}), {"denied": True})


if __name__ == "__main__":
    unittest.main()

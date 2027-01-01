"""hug.ui and hug.tui in a terminal. hug-dev and hug-tui alone pass the same tests."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from io import StringIO
from types import SimpleNamespace
from typing import Annotated, Literal

import hug

ALONE = hug._dev is None
TERMINAL = find_spec("curses") is not None and hasattr(os, "openpty")
HEAD = "import sys\nimport hug\nfrom typing import Annotated, Literal\n"
FORM = (
    HEAD
    + """
@hug.require(lambda count: count != 13, field="count", message="Not thirteen.")
def quote(count: Annotated[int, hug.Range(ge=1, le=50)], loud: bool = False,
          password: str = "", tags: list[str] = ()) -> str:
    '''Price an order.'''
    print("noise")
    return f"{count * 3} {loud} {len(password)} {tags}"

hug.tui.form(quote)
print("left")
"""
)
PAGE = (
    HEAD
    + """
from hug import ui

@ui.page("/", state=list)
def page(items):
    return ui.column(
        ui.display(f"Added {len(items)}" if items else "Empty"),
        ui.button("Add", items.append, 1, key="add"),
    )

hug.tui.run(page)
print("left")
"""
)


def talk(source, *steps):
    """Run a program in a terminal. Each step waits for text and then types."""
    import fcntl
    import pty
    import select
    import struct
    import termios

    parent, child = pty.openpty()
    fcntl.ioctl(child, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 100, 0, 0))
    before = termios.tcgetattr(child)
    with (
        tempfile.TemporaryDirectory() as folder,
        subprocess.Popen(
            [sys.executable, "-I", "-c", source],
            stdin=child,
            stdout=child,
            stderr=child,
            env={"TERM": "xterm-256color", "LC_ALL": "C.UTF-8", "HOME": folder},
            start_new_session=True,
        ) as process,
    ):
        seen = b""
        try:
            for wanted, typed in steps:
                seen, end = b"", time.monotonic() + 10
                while wanted.encode() not in seen:
                    if select.select([parent], [], [], 0.1)[0]:
                        seen += os.read(parent, 65536)
                    elif time.monotonic() > end or process.poll() is not None:
                        raise AssertionError((wanted, seen[-1500:]))
                os.write(parent, typed.encode())
            code = process.wait(10)
            while select.select([parent], [], [], 0.1)[0]:
                seen += os.read(parent, 65536)
            restored = termios.tcgetattr(child) == before
        finally:
            process.kill()
            os.close(parent)
            os.close(child)
    return code, restored, seen


@unittest.skipUnless(find_spec("_hug_tui") and TERMINAL, "needs hug-tui and curses")
class Terminal(unittest.TestCase):
    def test_a_function_as_a_form(self):
        """Rules, a mistake, a correction and a result, then a clean exit."""
        # Nothing has the focus at first. From count, four steps reach Submit.
        submit = "\t" * 4 + "\n"
        code, restored, seen = talk(
            FORM,
            ("count: (needed)", "\t" + submit),
            ("count: Required.", "\t\t\n"),
            ("count", "99\n"),
            ("count: 99", submit),
            ("Must be at least 1 and at most 50.", "q"),
            ("left", ""),
        )
        self.assertEqual((code, restored), (0, True), seen[-800:])

    def test_a_page(self):
        code, restored, seen = talk(
            PAGE, ("Empty", "\n"), ("Added 1", "\n"), ("2", "q"), ("left", "")
        )
        self.assertEqual((code, restored), (0, True), seen[-800:])

    def test_without_a_terminal(self):
        """It says so, and changes nothing."""
        done = subprocess.run(
            [sys.executable, "-I", "-c", FORM],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("Open an interactive terminal", done.stderr)


@unittest.skipUnless(find_spec("_hug_tui") and find_spec("curses"), "needs hug-tui")
class Form(unittest.TestCase):
    """The form itself, without a screen."""

    def form(self, function):
        from hug._tui_form import Form

        return Form(function)

    def test_answers(self):
        calls = []

        @hug.require(lambda count: count != 13, field="count", message="Not thirteen.")
        @hug.ensure(lambda result: result != "40")
        def order(
            count: Annotated[int, hug.Range(ge=1, le=50)],
            size: Literal["s", "l"] = "s",
            tags: list[str] | None = None,
            loud: bool = False,
        ) -> str:
            calls.append((count, size, tags, loud))
            return str(count)

        form = self.form(order)
        for draft, answer in (
            ({}, "count: Required."),
            ({"count": "x"}, "count: Must be a whole number."),
            ({"count": "0"}, "count: Must be at least 1 and at most 50."),
            ({"count": "13"}, "count: Not thirteen."),
            ({"count": "2", "size": "m"}, "size: Must be one of s, l."),
            ({"count": "2", "tags": "'a"}, "tags: Close the quotes around a value."),
        ):
            form.draft = draft
            self.assertEqual(form.answer(), answer)
        self.assertEqual(calls, [])
        form.draft = {"count": "2", "tags": "a 'b c'", "loud": "true"}
        self.assertEqual(form.answer(), "2")
        self.assertEqual(calls, [(2, "s", ["a", "b c"], True)])
        form.draft = {"count": "40"}
        self.assertIn("guarantee failed", form.answer())
        self.assertNotIn("40", form.answer())

    def test_results_are_public_and_failures_private(self):
        from dataclasses import dataclass

        @dataclass
        class Item:
            sku: str
            _cost: int

        def give() -> list[Item]:
            return [Item("a", 5), Item("b", 6)]

        def fail() -> None:
            raise RuntimeError("private")

        def busy() -> None:
            raise hug.Busy

        self.assertEqual(self.form(give).answer(), "sku: a; sku: b")
        self.assertNotIn("private", self.form(fail).answer())
        self.assertIn("Busy", self.form(busy).answer())

    def test_what_is_typed(self):
        """The default is there to edit, and text that has one can be emptied."""

        def note(
            mark: str = "(none)",
            tags: str = "",
            count: int = 3,
            other: str | None = None,
        ) -> str:
            return repr((mark, tags, count, other))

        class Screen:
            def ask(self, label, text, secret):
                self.start = text
                return self.typed

        form, screen = self.form(note), Screen()
        items = {item["name"]: item for item in form.inputs}
        for name, typed, start, shown in (
            ("mark", None, "(none)", "(none)"),
            ("mark", "", "(none)", "(empty)"),
            ("mark", "(none)", "", "(none)"),
            ("mark", "", "(none)", "(empty)"),
            ("tags", "", "", "(empty)"),
            ("count", "", "3", "3"),
            ("other", "", "", "(none)"),
        ):
            screen.typed = typed
            form.edit(screen, items[name])
            self.assertEqual((screen.start, form.shown(items[name])), (start, shown))
        self.assertEqual(form.answer(), "('', '', 3, None)")

    def test_nothing_is_written_over_the_screen(self):
        def noisy() -> int:
            print("out")
            print("err", file=sys.stderr)
            return 1

        form, screen = self.form(noisy), SimpleNamespace()
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            form.submit(screen)
        found = screen.message, out.getvalue(), err.getvalue()
        self.assertEqual(found, ("1", "", ""))

    def test_a_secret_is_never_shown(self):
        def enter(password: str = "hunter2", count: int = 1) -> int:
            return count

        form = self.form(enter)
        item = next(i for i in form.inputs if i["name"] == "password")
        self.assertEqual(form.shown(item), "(default)")
        form.draft["password"] = "secret"
        self.assertNotIn("secret", form.shown(item))

    def test_what_a_form_cannot_take(self):
        async def later() -> None: ...

        def record(value: dict) -> None: ...

        for function in (later, record):
            with self.assertRaises(TypeError):
                self.form(function)


@unittest.skipUnless(find_spec("_hug_tui") and find_spec("curses"), "needs hug-tui")
class Pages(unittest.TestCase):
    def test_a_session_without_a_terminal(self):
        from hug import ui

        @ui.page("/", state=list)
        def page(items):
            return ui.column(
                ui.display(f"{len(items)}"), ui.button("Add", items.append, 1, key="a")
            )

        view = hug.tui.View(ui.session(page))
        try:
            self.assertIn("0", str(view.frame(40, 10)))
            view.key("enter")
            self.assertIn("1", str(view.frame(40, 10)))
        finally:
            view.close()

    @unittest.skipUnless(ALONE, "hug-dev has these")
    def test_what_needs_hug_dev(self):
        for use in (lambda: hug.ui("/a"), lambda: hug.tui()):
            with self.assertRaisesRegex(ImportError, r"hug\[dev\]"):
                use()


@unittest.skipIf(find_spec("_hug_tui"), "hug-tui is here")
class Missing(unittest.TestCase):
    def test_what_to_install(self):
        for use in (lambda: hug.ui, lambda: hug.tui):
            with self.assertRaisesRegex(ImportError, r"hug\[tui\]"):
                use()


if __name__ == "__main__":
    unittest.main()

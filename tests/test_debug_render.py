"""Test opt-in diagnostics at the script boundary with and without Rich."""

import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from hug._debug import render


def _dispatch(command):
    command()


def _debug(command, *, show=(), full=False):
    try:
        _dispatch(command)
    except (TypeError, ValueError, RuntimeError) as exc:
        render(command, exc, show=show, full=full)


def _broken(name="morty"):
    # Neighboring source must stay private.
    print(name + 3)


class DebugRender(unittest.TestCase):
    def test_plain_source_and_scope(self):
        hook = sys.excepthook
        out, short, full = io.StringIO(), io.StringIO(), io.StringIO()
        with patch.dict(sys.modules, {"rich.console": None}), redirect_stdout(out):
            with redirect_stderr(short):
                _debug(_broken)
            with redirect_stderr(full):
                _debug(_broken, show=("name",), full=True)
        self.assertIs(sys.excepthook, hook)
        self.assertEqual(out.getvalue(), "")
        for text in (short.getvalue(), full.getvalue()):
            self.assertTrue(text.startswith("Traceback (most recent call last):"))
            self.assertIn("print(name + 3)", text)
            self.assertIn("TypeError: can only concatenate str", text)
            self.assertNotIn("Neighboring source", text)
            self.assertNotIn("_dispatch(", text)
            self.assertNotIn("    command()", text)
        self.assertNotIn("in _dispatch", short.getvalue())
        self.assertIn("in _dispatch", full.getvalue())
        self.assertNotIn("_debug(", short.getvalue())
        self.assertNotIn("morty", short.getvalue())
        self.assertIn('_debug(_broken, show=("name",), full=True)', full.getvalue())
        self.assertIn("name = 'morty'", full.getvalue())

    def test_only_explicit_safe_handler_values(self):
        def inner(name):
            raise ValueError("Invalid [red]text[/red]\x1b")

        def command(name="first", password="private", key="classified", count=0):
            if not count:
                return command("second", count=1)
            inner("third")

        output = io.StringIO()
        with redirect_stderr(output):
            _debug(command, show=("name", "count", "password", "key"))
        text = output.getvalue()
        self.assertIn("name = 'first'", text)
        self.assertIn("count = 0", text)
        self.assertIn("in inner", text)
        self.assertIn(r"Invalid [red]text[/red]\x1b", text)
        for word in ("private", "classified", "name = 'second'", "name = 'third'"):
            self.assertNotIn(word, text)

    def test_no_application_formatting_even_on_chained_errors(self):
        calls = []

        class Unsafe(str):
            def __repr__(self):
                calls.append("repr")
                return "private"

            __str__ = __repr__

        class Failure(RuntimeError):
            def __str__(self):
                calls.append("str")
                return "private"

        unsafe = Unsafe("unsafe-value")

        def command(name=unsafe, text="non\x1bprintable", hidden="hidden-value"):
            try:
                raise ValueError(name)
            except ValueError as exc:
                raise Failure([name]) from exc

        output = io.StringIO()
        with redirect_stderr(output):
            _debug(command, show=("name", "text"))
        text = output.getvalue()
        self.assertEqual(calls, [])
        self.assertIn("Failure", text)
        for word in (
            "private",
            "unsafe-value",
            "text = ",
            "hidden-value",
            "ValueError",
        ):
            self.assertNotIn(word, text)

    def test_optional_rich_rule_and_wrapping(self):
        try:
            import rich.console  # noqa: F401
        except ImportError:
            self.skipTest("Install rich to test styled tracebacks")

        def command():
            raise ValueError(
                "A long explanation that should wrap across multiple lines on a narrow screen."
            )

        for width in (60, 120):
            output = io.StringIO()
            with (
                patch.dict(os.environ, COLUMNS=str(width), NO_COLOR="1"),
                redirect_stderr(output),
            ):
                _debug(command)
            text = output.getvalue()
            self.assertIn("Traceback (most recent call last)", text)
            self.assertNotIn("Traceback (most recent call last):", text)
            self.assertEqual(
                "should wrap across multiple lines on a narrow screen" in text,
                width == 120,
            )

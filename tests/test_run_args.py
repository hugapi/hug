"""Opt-in positional collections use the normal trusted script boundary."""

import inspect
import io
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import hug


class RunArgs(unittest.TestCase):
    def invoke(self, command, *args, positional_collections=True, status=0):
        out, err = io.StringIO(), io.StringIO()
        with (
            patch.object(sys, "argv", ["sample.py", *args]),
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as exit_status,
        ):
            hug.run(command, positional_collections=positional_collections)
        self.assertEqual(exit_status.exception.code, status, err.getvalue())
        return out.getvalue(), err.getvalue()

    def test_paths_leave_trailing_scalar_and_python_keywords_intact(self):
        calls = []

        def show(files: list[Path], caption: str):
            calls.append((files, caption))

        original = inspect.signature(show)
        metadata = vars(show).copy()
        help_text, _ = self.invoke(show, "--help")
        self.assertIn("{files}... {caption}", help_text)
        completion, _ = self.invoke(show, "--completion", "bash")
        self.assertNotIn("--files", completion)
        self.invoke(show, "only-caption", status=2)
        self.invoke(show, "--files", "a", "caption", status=2)
        self.assertEqual(calls, [])
        self.invoke(show, "a", "b", "caption")
        self.assertEqual(calls, [([Path("a"), Path("b")], "caption")])
        self.assertEqual(inspect.signature(show), original)
        self.assertEqual(vars(show), metadata)
        show(files=[Path("c")], caption="direct")
        self.invoke(show, "--files", "d", "normal", positional_collections=False)
        self.assertEqual(calls[1:], [([Path("c")], "direct"), ([Path("d")], "normal")])

    def test_runner_uses_the_script_binding_only_when_requested(self):
        def show(files: list[Path], caption: str):
            print(caption, files[0].name)

        runner = hug.CliRunner(show, positional_collections=True)
        result = runner.invoke(["a", "b", "title"])
        self.assertEqual((result.exit_code, result.stdout), (0, "title a\n"))
        self.assertEqual(runner.invoke(["title"]).exit_code, 2)
        once = hug.test.invoke(show, "a", "b", "title", positional_collections=True)
        self.assertEqual((once.exit_code, once.stdout), (0, "title a\n"))
        self.assertEqual(hug.test.invoke(show, "a", "b", "title").exit_code, 2)
        self.assertEqual(hug.CliRunner(show).invoke(["a", "b", "title"]).exit_code, 2)
        with self.assertRaises(TypeError):
            hug.CliRunner(hug.commands(), positional_collections=True)
        with self.assertRaises(TypeError):
            hug.CliRunner(show, positional_collections="yes")

    def test_integer_tuple_and_invalid_values(self):
        def total(numbers: tuple[int, ...]):
            print(numbers)

        self.assertEqual(self.invoke(total, "2", "1", "2"), ("(2, 1, 2)\n", ""))
        for args in ((), ("2", "hello"), ("--numbers", "3")):
            out, err = self.invoke(total, *args, status=2)
            self.assertEqual(out, "")
            if "hello" in args:
                self.assertIn("Invalid value for 'numbers'", err)

    def test_explicit_and_keyword_only_options_remain_named(self):
        calls = []

        @hug.option("tags", "--tag")
        def show(
            items: list[int],
            tags: list[str],
            *,
            names: list[str],
            ranks: tuple[int, ...] = (1,),
        ):
            calls.append((items, tags, names, ranks))

        self.invoke(show, "1", "2", "--tag", "x", "--tag", "y", "--names", "Ada")
        self.assertEqual(calls, [([1, 2], ["x", "y"], ["Ada"], (1,))])

    def test_ambiguous_collections_and_group_policy_stop_dispatch(self):
        def ambiguous(left: list[int], right: list[int]):
            self.fail()

        for args in (["1", "2"], ["--help"], ["--completion", "bash"]):
            _, err = self.invoke(ambiguous, *args, status=2)
            self.assertIn("variadic", err)

        app = hug.commands()

        @app.cli
        def protected(values: list[int]):
            self.fail()

        _, err = self.invoke(protected, "1", status=2)
        self.assertIn("Group", err)
        with self.assertRaises(TypeError):
            hug.run(app, positional_collections=True)

"""Diagnostic scripts opt in to output without changing trusted dispatch rules."""

import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import hug


class DebugScripts(unittest.TestCase):
    def invoke(self, fn, *argv, status=1, with_context=False, **settings):
        out, err = io.StringIO(), io.StringIO()
        hook = sys.excepthook
        with (
            patch.object(sys, "argv", ["local.py", *argv]),
            patch.dict(os.environ, {"HUG_STANDARD_TRACEBACK": "", "NO_COLOR": "1"}),
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as stopped,
        ):
            if with_context:
                hug.debug_with_context(fn)
            else:
                hug.debug(fn, **settings)
        self.assertIs(sys.excepthook, hook)
        self.assertEqual(stopped.exception.code, status, err.getvalue())
        return out.getvalue(), err.getvalue()

    def test_opt_in_is_scoped_to_the_script_and_never_retries(self):
        calls = []

        def main(name: str = "example"):
            calls.append(name)
            raise RuntimeError("local problem")

        self.assertIn("Usage", self.invoke(main, "--help", status=0)[0])
        self.assertNotIn("Traceback", self.invoke(main, "--name", status=2)[1])
        self.assertFalse(calls)
        out, err = self.invoke(main, "--name", "selected", show=("name",))
        self.assertEqual(out, "")
        self.assertIn("name = 'selected'", err)
        self.assertIn("RuntimeError: local problem", err)
        self.assertNotIn("hug.debug(", err)
        self.assertIn("hug.debug(", self.invoke(main, full=True)[1])
        self.assertNotIn("name =", self.invoke(main, "--traceback", show=("name",))[1])
        self.assertEqual(calls, ["selected", "example", "example"])
        result = hug.CliRunner(main).invoke([], env={"HUG_STANDARD_TRACEBACK": "1"})
        self.assertNotIn("local problem", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_private_values_cannot_be_selected(self):
        calls = []

        @hug.option("hidden", hidden=True)
        @hug.option("masked", prompt="Name", hide_input=True)
        @hug.option("source", env="NAME")
        @hug.option("access", "--api-key")
        def main(
            hidden: str = "",
            masked: str = "",
            source: str = "",
            access: str = "",
            password: str = "",
        ):
            calls.append(True)

        for field in ("hidden", "masked", "source", "access", "password", "unknown"):
            with self.subTest(field=field):
                _, err = self.invoke(main, status=2, show=(field,))
                self.assertIn("Only public command inputs", err)
                self.assertNotIn("Traceback", err)
        self.assertFalse(calls)

    def test_source_context_is_explicit_and_limited_to_the_handler(self):
        def fail():
            # Private neighboring line
            # Public explanation
            raise ValueError("stop")

        err = self.invoke(fail, context=1)[1]
        self.assertEqual(self.invoke(fail, with_context=True)[1], err)
        self.assertIn("Public explanation", err)
        self.assertNotIn("Private neighboring", err)
        self.assertNotIn("Public explanation", self.invoke(fail)[1])
        self.assertNotIn("def fail", self.invoke(fail, context=100)[1])
        for value in (-1, True, "all"):
            with self.assertRaises(ValueError):
                hug.debug(fail, context=value)

    def test_standard_mode_leaves_exception_to_python(self):
        def fail():
            raise LookupError("intentional")

        with patch.object(sys, "argv", ["script.py"]):
            with self.assertRaisesRegex(LookupError, "intentional"):
                hug.debug(fail, rich=False)
            with (
                patch.dict(os.environ, {"HUG_STANDARD_TRACEBACK": "1"}),
                self.assertRaisesRegex(LookupError, "intentional"),
            ):
                hug.debug(fail)

    def test_denial_interrupt_and_control_flow(self):
        def deny():
            raise PermissionError("private")

        def stop():
            raise KeyboardInterrupt

        def success():
            print("once")

        for fn, code in ((deny, 1), (stop, 130)):
            _, err = self.invoke(fn, status=code)
            self.assertNotIn("Traceback", err)
            self.assertNotIn("private", err)
        self.assertEqual(self.invoke(success, status=0), ("once\n", ""))
        for show in (True, "name", ("_hidden",), (None,)):
            with self.assertRaises(TypeError):
                hug.debug(success, show=show)
        with self.assertRaises(ValueError):
            hug.debug(success, rich=False, full=True)
        with self.assertRaises(TypeError):
            hug.debug(hug.commands())

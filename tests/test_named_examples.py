"""Trusted examples run only for an explicit expectation and selected target."""

import inspect
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug._example_runs import examples, run_examples

import hug
from test_runtime import HUG


class ExampleDescriptions(unittest.TestCase):
    def test_examples_preserve_identity_and_are_immutable_in_source_order(self):
        calls = []

        def quote(weight: float, international: bool = False):
            calls.append(weight)
            return weight * (4.50 if international else 1.25)

        signature = inspect.signature(quote)
        sample = hug.example(weight=10, international=True).named(" International ")
        local = hug.example(weight=10).returns(12.5).named("Local")
        decorated = sample.returns(45)(local(quote))
        self.assertIs(decorated, quote)
        self.assertEqual(inspect.signature(quote), signature)
        self.assertFalse(hasattr(quote, "__wrapped__"))
        first, second = examples(quote)
        self.assertEqual(sample.kind, "input")
        self.assertEqual(first.name, "International")
        self.assertEqual(first.inputs, {"weight": 10, "international": True})
        self.assertEqual(first.expected, 45)
        self.assertEqual(second.name, "Local")
        with self.assertRaises(TypeError):
            first.inputs["weight"] = 20
        with self.assertRaises(AttributeError):
            first.name = "Changed"
        self.assertEqual(calls, [])
        self.assertEqual(
            run_examples(quote), (("International", True), ("Local", True))
        )
        self.assertEqual(calls, [10, 10])

    def test_literal_limits_and_names(self):
        for value in (None, True, -(1 << 63), (1 << 63) - 1, 1.5, "é" * 2048):
            case = hug.example(value=value).named("é" * 80).returns(value)
            self.assertEqual(case.expected, value)
        for value in (
            [],
            {},
            b"bytes",
            object(),
            float("nan"),
            float("inf"),
            -(1 << 63) - 1,
            1 << 63,
            "é" * 2049,
            "\ud800",
        ):
            with self.subTest(value=type(value)), self.assertRaises(ValueError):
                hug.example(value=value)
            with self.assertRaises(ValueError):
                hug.example().returns(value)
        for name in (" ", "x" * 81, "unsafe\n", "x\x1b[31m"):
            with self.assertRaises(ValueError):
                hug.example().named(name)
        for key in ("_actor", "auth_token", "apiKey", "key", "passWord", "not valid"):
            with self.assertRaises(ValueError):
                hug.example(**{key: "example"})

    def test_chaining_and_duplicate_cases_fail_without_invoking(self):
        def shipping(weight, international=False):
            raise AssertionError

        case = hug.example(weight=1, international=True).named("Fast").returns(45)
        case(shipping)
        with self.assertRaises(ValueError):
            hug.example(international=True, weight=1)(shipping)
        with self.assertRaises(ValueError):
            hug.example(weight=2).named("Fast")(shipping)
        with self.assertRaises(ValueError):
            case.named("Other")
        with self.assertRaises(ValueError):
            case.raises(ValueError)
        with self.assertRaises(ValueError):
            hug.example().raises(ValueError).returns(None)
        for error in (ValueError(), KeyboardInterrupt, 1):
            with self.assertRaises(TypeError):
                hug.example().raises(error)
        self.assertEqual(examples(shipping), (case,))

    def test_reject_mismatched_or_sensitive_signatures_including_defaults(self):
        for function in (
            lambda x, /: x,
            lambda x, *, y: y,
            lambda **kwargs: kwargs,
            lambda x, _actor=None: x,
            lambda x, password=None: x,
            lambda x, secret_key=None: x,
        ):
            with self.assertRaises(ValueError):
                hug.example(x=1)(function)
            self.assertEqual(examples(function), ())

    def test_null_results_bool_and_numeric_comparison(self):
        @hug.example(value=True).returns(1)
        @hug.example(value=1).returns(True)
        @hug.example(value=0).returns(0.0)
        @hug.example(value=None).returns(None)
        @hug.example(value="text").raises(ValueError)
        def echo(value):
            return value

        self.assertEqual(
            [ok for _, ok in run_examples(echo)], [False, False, True, True, False]
        )


class NamedExampleCommand(unittest.TestCase):
    def run_case(self, source, code):
        with tempfile.TemporaryDirectory(prefix="example project ") as directory:
            root = Path(directory)
            (root / "file.py").write_text(
                "import hug\nfrom pathlib import Path\n" + source, encoding="utf-8"
            )
            proc = subprocess.run(
                [HUG, "test", "quote"],
                cwd=root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(proc.returncode, code, proc)
            self.assertFalse((root / "unexpected").exists())
            self.assertNotIn("PRIVATE", proc.stdout + proc.stderr)
            return proc.stdout + proc.stderr

    def test_input_only_is_not_permission_to_run(self):
        output = self.run_case(
            """
@hug.example(weight=10)
def quote(weight: float):
    Path("unexpected").touch()
""",
            2,
        )
        self.assertIn("no runnable examples", output)

    def test_doctest_and_assertion_each_run_once(self):
        output = self.run_case(
            '''
@hug.example(weight=2).returns(4)
@hug.get("/double")
def quote(weight: int):
    """Double the weight.

    >>> quote(1)
    2
    """
    marker = Path(str(weight))
    if marker.exists():
        Path("unexpected").touch()
    marker.touch()
    return weight * 2
''',
            0,
        )
        self.assertIn("Example 1: passed", output)
        self.assertIn("2 examples, 0 failed", output)

    def test_async_selected_examples_only_in_source_order(self):
        output = self.run_case(
            """
import asyncio

@hug.example(value=0).returns(None)
def unrelated(value):
    Path("unexpected").touch()

@hug.example(weight=10, international=True).named("International").returns(45)
@hug.example(weight=-1).named("Refused").raises(ValueError)
@hug.example(weight=0)
async def quote(weight: float, international: bool = False):
    await asyncio.sleep(0)
    if weight == 0:
        Path("unexpected").touch()
    if weight < 0:
        raise ValueError("PRIVATE rejection")
    return weight * (4.5 if international else 1.25)
""",
            0,
        )
        self.assertLess(output.index("International"), output.index("Refused"))
        self.assertIn("2 examples, 0 failed", output)

    def test_mismatches_do_not_echo_inputs_answers_output_or_traceback(self):
        output = self.run_case(
            """
import sys

@hug.example(text="PRIVATE input").named("Wrong result").returns("PRIVATE expectation")
@hug.example(text="other").named("Wrong error").raises(TypeError)
def quote(text: str):
    print("PRIVATE output")
    print("PRIVATE error", file=sys.stderr)
    if text == "other":
        raise ValueError("PRIVATE exception")
    return "PRIVATE actual"
""",
            1,
        )
        self.assertIn("Wrong result", output)
        self.assertIn("Wrong error", output)
        self.assertIn("2 examples, 2 failed", output)
        self.assertNotIn("Traceback", output)

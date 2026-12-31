"""Range declarations on ordinary CLI functions, exercised via installed Hug."""

import inspect
import unittest
from functools import wraps
from typing import Annotated

import hug


class CommandBounds(unittest.TestCase):
    def test_inclusive_limits_share_help_and_reject_before_setup(self):
        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        def rate(item: int, age: int = 20, score: float = 0.0):
            calls.append((item, age, score))

        original = inspect.signature(rate)
        decorate = hug.bounds(item=(0, 1000), age=(18, None), score=(None, 100))
        self.assertIs(decorate(rate), rate)
        self.assertEqual(inspect.signature(rate), original)
        app.cli(rate)
        runner = hug.CliRunner(app)
        result = runner.invoke(["rate", "--help"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertIn("<int range> 0<=x<=1000", result.stdout)
        self.assertIn("<int range> 18<=x", result.stdout)
        self.assertIn("<float range> x<=100", result.stdout)
        for args, label in (
            (["1001"], "item"),
            (["--", "-1"], "item"),
            (["5", "--age", "17"], "--age"),
            (["5", "--score", "100.5"], "--score"),
        ):
            result = runner.invoke(["rate", *args])
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn("outside_bounds", result.stderr)
            self.assertIn(f"Invalid value for '{label}'", result.stderr)
        for args in ([], ["1", "--age", "18", "--age", "20"], ["1", "--score", "nan"]):
            self.assertEqual(runner.invoke(["rate", *args]).exit_code, 2)
        self.assertEqual(calls, [])
        for args in (
            ["0", "--age", "18", "--score", "100"],
            ["1000"],
            ["2", "--score", "-5.5"],
        ):
            result = runner.invoke(["rate", *args])
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(
            calls,
            ["setup", (0, 18, 100.0), "setup", (1000, 20, 0.0), "setup", (2, 20, -5.5)],
        )
        self.assertIs(type(calls[1][2]), float)
        rate(item=-5, age=0, score=101.5)
        self.assertEqual(calls[-1], (-5, 0, 101.5))

    def test_bounds_and_clamping_are_separate_decisions(self):
        calls = []

        @hug.bounds(item=(5, 5))
        @hug.option("rank", clamp=(None, 10))
        @hug.option("score", clamp=(0, 100))
        def rate(item: int, rank: int = 0, score: float = 0.0):
            calls.append((item, rank, score))

        self.assertEqual(hug.test.invoke(rate, "4").exit_code, 2)
        self.assertEqual(hug.test.invoke(rate, "6").exit_code, 2)
        result = hug.test.invoke(rate, "5", "--rank", "11", "--score", "-5")
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(calls, [(5, 10, 0.0)])
        rate(6, 11, -5.0)
        self.assertEqual(calls[-1], (6, 11, -5.0))

    def test_invalid_pairs_are_rejected_before_decoration(self):
        with self.assertRaises(ValueError):
            hug.bounds()
        for name in ("_pin", "not-an-input", ""):
            with self.assertRaises(ValueError):
                hug.bounds(**{name: (0, 1)})
        for pair in (None, 1, [0, 1], (0,), (0, 1, 2)):
            with self.assertRaises(TypeError):
                hug.bounds(age=pair)
        for pair in (
            (False, 1),
            (0, "2"),
            (1.1, 1),
            (None, None),
            (0, float("nan")),
            (float("-inf"), 1),
            (0, 1 << 63),
        ):
            with self.assertRaises(ValueError):
                hug.bounds(age=pair)

    def test_only_plain_numbers_with_valid_defaults(self):
        for annotation in (
            str,
            bool,
            list[int],
            int | None,
            Annotated[int, hug.Range(ge=1)],
            Annotated[int, hug.Option()],
        ):

            @hug.bounds(value=(0, 10))
            def invalid(value: annotation):
                self.fail("invalid field reached handler")

            result = hug.test.invoke(invalid, "--help")
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("plain int or float", result.stderr)

        for annotation, default in (
            (int, False),
            (int, 0.5),
            (int, None),
            (int, 11),
            (int, 1 << 64),
            (float, float("inf")),
        ):

            @hug.bounds(value=(0, 10))
            def bad_default(value: annotation = default):
                self.fail("invalid default reached handler")

            for args in ([], ["--help"], ["--value", "1"]):
                result = hug.test.invoke(bad_default, *args)
                self.assertEqual(result.exit_code, 2, result)

        @hug.bounds(value=(1.5, 10))
        def fractional(value: int):
            self.fail("fractional limit reached handler")

        self.assertEqual(hug.test.invoke(fractional, "2").exit_code, 2)

    def test_bounds_survive_wrapping(self):
        seen = []

        @hug.bounds(count=(0, 9999))
        def original(count: int = 10):
            seen.append(count)

        for updated in ((), ("__dict__",)):

            @wraps(original, updated=updated)
            def wrapped(*args, **kwargs):
                return original(*args, **kwargs)

            help_result = hug.test.invoke(wrapped, "--help")
            self.assertEqual(help_result.exit_code, 0, help_result)
            result = hug.test.invoke(wrapped, "--count", "43827")
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("43827", result.stderr)
            self.assertEqual(hug.test.invoke(wrapped).exit_code, 0)
        self.assertEqual(seen, [10, 10])

    def test_range_does_not_expose_private_defaults(self):
        @hug.bounds(pin=(0, 9999))
        def submit(pin: int = 6743):
            self.fail("sensitive input unexpectedly dispatched")

        result = hug.test.invoke(submit, "--help")
        self.assertEqual(result.exit_code, 2, result)
        self.assertNotIn("6743", result.stdout + result.stderr)
        self.assertIn("secret values", result.stderr)

    def test_unknown_names_and_conflicting_declarations(self):
        decorate = hug.bounds(value=(1, 10))
        for conflict in (
            decorate,
            hug.option("value"),
            hug.argument("value"),
            hug.bounds(other=(0, 1)),
        ):

            @conflict
            @decorate
            def invalid(value: int):
                self.fail("ambiguous command reached handler")

            result = hug.test.invoke(invalid, "--help")
            self.assertEqual(result.exit_code, 2, result)
            self.assertTrue("value" in result.stderr or "other" in result.stderr)


class CommandCounts(unittest.TestCase):
    def test_counted_switches_keep_python_calls_and_reject_before_setup(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        @hug.count("verbose", "-v", minimum=1)
        @hug.count("quiet", "-q", maximum=3, env="TEST_QUIET", help="Lower volume")
        def report(verbose: int, quiet: int = 0):
            events.append((verbose, quiet))

        self.assertEqual(
            str(inspect.signature(report)), "(verbose: int, quiet: int = 0)"
        )
        report(0)
        report(quiet=4, verbose=1)
        self.assertEqual(events, [(0, 0), (1, 4)])
        events.clear()
        runner = hug.CliRunner(app)
        result = runner.invoke(["report", "--help"])
        for label in (
            "-v, --verbose",
            "1<=x",
            "[required]",
            "-q, --quiet",
            "0<=x<=3",
            "Lower volume",
        ):
            self.assertIn(label, result.stdout)
        for args, value in (
            ([], "1"),
            (["-vqqqq"], "1"),
            (["-v"], "-1"),
            (["-v"], "4"),
            (["--verbose=1"], "0"),
        ):
            result = runner.invoke(["report", *args], env={"TEST_QUIET": value})
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
        self.assertEqual(events, [])
        for args, value in ((["-vvqqq"], "4"), (["--verbose"], "2"), (["-v"], None)):
            result = runner.invoke(["report", *args], env={"TEST_QUIET": value})
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(events, ["setup", (2, 3), "setup", (1, 2), "setup", (1, 0)])

    def test_inferred_counter_and_default_map(self):
        events = []

        @hug.count("-v", maximum=2)
        def report(verbose: int = 0):
            events.append(verbose)

        runner = hug.CliRunner(report)
        self.assertEqual(runner.invoke([], default_map={"verbose": 3}).exit_code, 2)
        self.assertEqual(runner.invoke([], default_map={"verbose": 1}).exit_code, 0)
        self.assertEqual(
            runner.invoke(["-vv"], default_map={"verbose": 3}).exit_code, 0
        )
        self.assertEqual(events, [1, 2])

    def test_counter_declaration_errors(self):
        for bad in (True, 1.5, -1, 2**63):
            with self.assertRaises(ValueError):
                hug.count(maximum=bad)
        with self.assertRaises(ValueError):
            hug.count(minimum=3, maximum=2)
        with self.assertRaises(ValueError):
            hug.count("-h")
        with self.assertRaises(TypeError):
            hug.count("-v", "-q")

        @hug.count()
        def wrong_type(value: float):
            self.fail()

        @hug.count("-v")
        @hug.option()
        def duplicate(value: int):
            self.fail()

        @hug.count()
        def ambiguous(a: int, b: int):
            self.fail()

        @hug.count()
        def invalid_default(value: int = -1):
            self.fail()

        for function in (wrong_type, duplicate, ambiguous, invalid_default):
            result = hug.test.invoke(function, "--help")
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)

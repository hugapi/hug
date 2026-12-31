"""Numeric CLI limits on positional arguments and named options."""

import inspect
import unittest
from typing import Annotated

import hug


class NumericLimits(unittest.TestCase):
    def test_conflicts_fail_when_declared(self):
        for marker in (hug.Argument, hug.Option):
            for key in ("ge", "gt", "le", "lt"):
                self.assertIs(
                    inspect.signature(marker).parameters[key].kind,
                    inspect.Parameter.KEYWORD_ONLY,
                )
        for declare in (hug.Argument, hug.Option, hug.argument, hug.option):
            for settings in (
                {"ge": 0, "bounds": (1, None)},
                {"le": 1, "bounds": (None, 0)},
                {"gt": 0, "ge": 1},
                {"lt": 1, "le": 0},
                {"gt": 0, "clamp": (0, None)},
                {"lt": 1, "clamp": (None, 1)},
                {"ge": 2, "le": 1},
                {"ge": 1, "lt": 1},
                {"gt": 1, "le": 1},
                {"gt": 1, "lt": 1},
                {"ge": False},
                {"lt": float("inf")},
                {"gt": float("nan")},
                {"le": 1 << 63},
            ):
                with (
                    self.subTest(declare=declare, settings=settings),
                    self.assertRaises(ValueError),
                ):
                    declare(**settings)

    def test_decorators_apply_after_parsing_and_before_setup(self):
        seen = []
        app = hug.CLI(callback=lambda: seen.append("setup"))

        @app.cli
        @hug.argument("level", ge=-2, lt=2)
        @hug.option("scale", gt=-0.5, le=2.5, env="TEST_SCALE")
        def rate(level: int, scale: float = 1.0):
            seen.append((level, scale))

        help_result = hug.test.invoke(app, "rate", "--help")
        self.assertEqual(help_result.exit_code, 0, help_result)
        self.assertIn("<int range> -2<=x<2", help_result.stdout)
        self.assertIn("<float range> -0.5<x<=2.5", help_result.stdout)
        for args, correction in (
            (("--", "-3"), "greater than or equal to -2"),
            (("2",), "less than 2"),
            (("0", "--scale=-0.5"), "greater than -0.5"),
            (("0", "--scale=3"), "less than or equal to 2.5"),
        ):
            result = hug.test.invoke(app, "rate", *args)
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn("outside_bounds", result.stderr)
            self.assertIn(correction, result.stderr)
        for value in ("-0.5", "bad"):
            result = hug.test.invoke(app, "rate", "0", env={"TEST_SCALE": value})
            self.assertEqual(result.exit_code, 2, result)
        self.assertEqual(seen, [])
        self.assertEqual(hug.test.invoke(app, "rate", "--", "-2").exit_code, 0)
        result = hug.test.invoke(app, "rate", "1", env={"TEST_SCALE": "2.5"})
        self.assertEqual(result.exit_code, 0, result)
        rate(5, -3.0)
        self.assertEqual(seen, ["setup", (-2, 1.0), "setup", (1, 2.5), (5, -3.0)])

    def test_markers_check_prompts_and_preserve_tuple_limits(self):
        seen = []

        def choose(
            rank: Annotated[int, hug.Argument(gt=0, le=2)],
            score: Annotated[int, hug.Option(ge=5, lt=10, prompt="Score")],
        ):
            seen.append((rank, score))

        for rank, score in (("0", "5"), ("2", "10")):
            result = hug.test.invoke(choose, rank, input=score + "\n")
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("outside_bounds", result.stderr)
        self.assertEqual(seen, [])
        self.assertEqual(hug.test.invoke(choose, "2", input="5\n").exit_code, 0)

        @hug.argument("rank", ge=2, le=2)
        @hug.option("score", bounds=(5, 10))
        def fixed(rank: int, score: int = 5):
            seen.append((rank, score))

        self.assertEqual(hug.test.invoke(fixed, "2", "--score=10").exit_code, 0)
        self.assertEqual(hug.test.invoke(fixed, "2", "--score=11").exit_code, 2)
        self.assertEqual(seen, [(2, 5), (2, 10)])

    def test_plain_numbers_only_and_no_second_range(self):
        for marker in (hug.Argument, hug.Option):
            for kind in (str, bool, list[int], int | None):

                def invalid(value: Annotated[kind, marker(gt=0)]):
                    self.fail("unsupported type dispatched")

                result = hug.test.invoke(invalid, "--help")
                self.assertEqual(result.exit_code, 2, result)
                self.assertIn("plain int or float", result.stderr)

            def mixed(value: Annotated[int, marker(lt=5), hug.Range(ge=1)]):
                self.fail("conflicting ranges dispatched")

            result = hug.test.invoke(mixed, "--help")
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("without another range", result.stderr)

    def test_invalid_defaults_and_unrepresentable_integer_intervals(self):
        @hug.option(gt=0)
        def invalid_default(value: int = 0):
            self.fail("invalid default dispatched")

        @hug.argument(gt=0, lt=1)
        def empty(value: int):
            self.fail("empty integer interval dispatched")

        for command in (invalid_default, empty):
            result = hug.test.invoke(command, "--help")
            self.assertEqual(result.exit_code, 2, result)

"""Shared parsers preserve the Python signature and CLI field binding."""

import inspect
import unittest
from dataclasses import dataclass
from typing import Annotated

import hug


@dataclass
class Color:
    name: str


class CommandParse(unittest.TestCase):
    def test_positional_and_named_conversion_before_setup(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        def convert(word):
            events.append(word)
            if word == "bad":
                raise ValueError("private details")
            if word == "wrong":
                return word
            return Color(word.upper())

        def paint(front: Color, back: Color = "blue"):
            events.append((front, back))

        original = inspect.signature(paint)
        self.assertIs(hug.parse(convert, "front", "back")(paint), paint)
        self.assertEqual(inspect.signature(paint), original)
        app.cli(paint)
        runner = hug.CliRunner(app)
        result = runner.invoke(["paint", "--help"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertIn("{front}", result.stdout)
        self.assertIn("--back", result.stdout)
        self.assertNotIn("blue", result.stdout)
        for args in ([], ["red", "--back"], ["red", "--back", "gray", "--back", "tan"]):
            self.assertEqual(runner.invoke(["paint", *args]).exit_code, 2)
        self.assertEqual(events, [])
        for word in ("bad", "wrong"):
            result = runner.invoke(["paint", "red", "--back", word])
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn("--back", result.stderr)
            self.assertNotIn("private details", result.stderr)
            self.assertEqual(events, ["red", word])
            events.clear()
        for args, back in (([], "blue"), (["--back", "tan"], "tan")):
            result = runner.invoke(["paint", "red", *args])
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(
                events, ["red", back, "setup", (Color("RED"), Color(back.upper()))]
            )
            events.clear()
        paint(front=Color("red"))
        self.assertEqual(events, [(Color("red"), "blue")])

    def test_keyword_only_and_positional_only_inputs(self):
        values = []

        @hug.parse(Color, "front", "back")
        def paint(front: Color, /, *, back: Color):
            values.append((front, back))

        result = hug.test.invoke(paint, "red", "--back", "blue")
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(hug.test.invoke(paint, "red", "blue").exit_code, 2)
        self.assertEqual(values, [(Color("red"), Color("blue"))])

    def test_invalid_declarations_are_refused(self):
        with self.assertRaises(TypeError):
            hug.parse(Color)
        with self.assertRaises(TypeError):
            hug.parse(Color, None)
        for names in (("_private",), ("front", "front"), ("bad-name",)):
            with self.assertRaises(ValueError):
                hug.parse(Color, *names)

        async def async_parser(word):
            return Color(word)

        def generator(word):
            yield Color(word)

        class Deferred:
            async def __call__(self, word):
                return Color(word)

        for converter in (None, 5, async_parser, generator, Deferred()):
            with self.assertRaises(TypeError):
                hug.parse(converter, "front")

    def test_conflicts_do_not_run_the_converter(self):
        calls = []

        def parse(word):
            calls.append(word)
            return Color(word)

        for other in (
            hug.option("value"),
            hug.parse(parse, "value"),
            hug.parse(parse, "other"),
            hug.bounds(value=(0, 2)),
        ):

            @other
            @hug.parse(parse, "value")
            def invalid(value: Color):
                self.fail("ambiguous command reached handler")

            self.assertEqual(hug.test.invoke(invalid, "red").exit_code, 2)

        @hug.parse(parse, "value")
        def conflict(value: Annotated[Color, hug.Argument()]):
            self.fail("ambiguous command reached handler")

        result = hug.test.invoke(conflict, "red")
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("plain parameter", result.stderr)
        self.assertEqual(calls, [])

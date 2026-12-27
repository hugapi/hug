"""One server rule, safe hints for controls, unchanged Python calls."""

import unittest
from dataclasses import dataclass
from typing import Annotated

import hug
from hug import _native, _worker

Minutes = Annotated[int, hug.Duration("minutes")]


@hug.requires_positive("minutes", field="alarm", message="Set minutes first.")
@dataclass
class Options:
    minutes: Minutes = 0
    alarm: bool = False


class DurationTests(unittest.TestCase):
    def test_switch_cannot_override_authoritative_dependency(self):
        calls = []

        def schedule(options: Options):
            calls.append(options)
            return options.minutes

        def exercise(plan):
            self.assertEqual(plan[3].durations, {"options.minutes": "minutes"})
            self.assertEqual(
                plan[3].available,
                {
                    "options.alarm": {
                        "op": "positive",
                        "field": "options.minutes",
                        "message": "Set minutes first.",
                    }
                },
            )
            send = _native.desktop_form(plan).submit
            self.assertEqual(
                send({"options.alarm": "true"})["errors"],
                {"options.alarm": "Set minutes first."},
            )
            self.assertEqual(send({"options.minutes": "-1"})["status"], "invalid")
            self.assertEqual(calls, [])
            self.assertEqual(send({})["value"], 0)
            self.assertEqual(
                send({"options.minutes": "5", "options.alarm": "true"})["value"], 5
            )
            self.assertEqual(calls, [Options(), Options(5, True)])

        _worker._fixture_plan(schedule, "ui", exercise)
        self.assertEqual(schedule(Options(-1, True)), -1)

    def test_invalid_declarations(self):
        with self.assertRaises(ValueError):
            hug.Duration("days")

        @hug.requires_positive("value", field="flag", message="Invalid")
        def edit(value: str, flag: bool = False):
            pass

        with self.assertRaisesRegex(ValueError, "positive dependency"):
            _worker._fixture_plan(edit, "ui", self.fail)

        def bad(value: Annotated[str, hug.Duration("seconds")]):
            pass

        with self.assertRaisesRegex(ValueError, "Duration"):
            _worker._fixture_plan(bad, "ui", self.fail)

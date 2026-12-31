"""An explicit collection factory can supply zero items without skipping validation."""

import unittest
from typing import Annotated

import hug


class EmptyCollectionFactory(unittest.TestCase):
    def test_empty_list_is_fresh_and_only_created_when_selected(self):
        calls = []

        def empty_list() -> list[str]:
            calls.append("factory")
            return []

        @hug.option(default_factory=empty_list, env="TEST_FACTORY_NAMES")
        def show(names: list[str]):
            print(names)
            names.append("modified")

        runner = hug.CliRunner(show)
        for args in (["--help"], ["--completion", "bash"]):
            self.assertEqual(runner.invoke(args, prog_name="show").exit_code, 0)
        for args, env, defaults, expected in (
            (["--names", "Ada"], "Grace", {"names": ["Lin"]}, "['Ada']"),
            ([], "Grace", {"names": ["Lin"]}, "['Grace']"),
            ([], None, {"names": ["Lin"]}, "['Lin']"),
            ([], None, {}, "[]"),
            ([], None, {}, "[]"),
        ):
            result = runner.invoke(
                args, env={"TEST_FACTORY_NAMES": env}, default_map=defaults
            )
            self.assertEqual(
                (result.exit_code, result.stdout, result.stderr),
                (0, expected + "\n", ""),
            )
        self.assertEqual(calls, ["factory", "factory"])
        with self.assertRaises(TypeError):
            show()

    def test_required_and_fixed_width_inputs_remain_required(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        @app.cli
        def pair(values: Annotated[tuple[int, int], hug.Option(default_factory=tuple)]):
            events.append(values)

        @app.cli
        def required(values: list[int]):
            events.append(values)

        @app.cli
        def invalid(
            values: Annotated[
                list[int], hug.Option(default_factory=lambda: ["private"])
            ],
        ):
            events.append(values)

        runner = hug.CliRunner(app)
        for name, defaults in (
            ("pair", {}),
            ("required", {}),
            ("required", {"required": {"values": []}}),
            ("invalid", {}),
        ):
            result = runner.invoke([name], default_map=defaults)
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn("--values", result.stderr)
            self.assertNotIn("private", result.stderr)
        self.assertEqual(events, [])

    def test_empty_argument_still_runs_check_before_setup(self):
        events = []
        app = hug.CLI(callback=lambda: events.append("setup"))

        def nonempty(values):
            events.append(values)
            return bool(values)

        @app.cli
        @hug.argument(default_factory=list, check=nonempty)
        def add(values: list[int]):
            events.append("handler")

        result = hug.test.invoke(app, "add")
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("Invalid value for 'values'", result.stderr)
        self.assertEqual(events, [[]])
        self.assertEqual(hug.test.invoke(app, "add", "3").exit_code, 0)
        self.assertEqual(events, [[], [3], "setup", "handler"])

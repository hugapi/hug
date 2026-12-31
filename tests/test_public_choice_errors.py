"""Only an explicitly public choice may appear in a rejected-input diagnostic."""

import unittest
from enum import StrEnum
from typing import Literal

import hug


class Network(StrEnum):
    simple = "simple"
    conv = "conv"
    lstm = "lstm"


class PublicChoiceErrors(unittest.TestCase):
    def test_enum_shows_only_explicit_argv_values_and_preserves_types(self):
        calls = []

        @hug.option(show_in_errors=True)
        def train(network: Network = Network.simple):
            calls.append(network)

        runner = hug.CliRunner(train)
        for word in ("CONV", "capsule", "π\x1b\n\u2028"):
            result = runner.invoke(["--network", word])
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn("Invalid value for '--network'", result.stderr)
            self.assertIn(f"{word!r} is not one of", result.stderr)
            for choice in Network:
                self.assertIn(choice.value, result.stderr)
            self.assertEqual(len(result.stderr.splitlines()), 1)
        result = runner.invoke([], default_map={"network": "private"})
        self.assertEqual(result.exit_code, 2, result)
        self.assertNotIn("private", result.stderr)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke([]).exit_code, 0)
        self.assertEqual(runner.invoke(["--network", "conv"]).exit_code, 0)
        train(Network.lstm)
        self.assertIs(calls[0], Network.simple)
        self.assertIs(calls[1], Network.conv)
        self.assertIs(calls[2], Network.lstm)

    def test_literal_option_does_not_publish_other_fields(self):
        @hug.option("mode", "--style", show_in_errors=True)
        def render(title: str, mode: Literal["light", "dark"] = "light"):
            self.fail("invalid style reached the handler")

        result = hug.CliRunner(render).invoke(["private", "--style=dim"])
        self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
        self.assertIn("Invalid value for '--style'", result.stderr)
        self.assertIn("'dim' is not one of", result.stderr)
        self.assertIn("light", result.stderr)
        self.assertIn("dark", result.stderr)
        self.assertNotIn("private", result.stderr)

    def test_only_the_failed_collection_member_is_shown(self):
        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        @app.cli
        @hug.argument("scoops", show_in_errors=True)
        @hug.option("toppings", "--topping", show_in_errors=True)
        def order(
            scoops: tuple[int, Literal["vanilla", "chocolate"]],
            toppings: list[Literal["nuts", "fudge"]],
        ):
            calls.append((scoops, toppings))

        runner = hug.CliRunner(app)
        for words, label, rejected, choices in (
            (
                "39217 mint --topping private",
                "scoops",
                "mint",
                ("vanilla", "chocolate"),
            ),
            (
                "39217 vanilla --topping nuts --topping caramel --topping private",
                "--topping",
                "caramel",
                ("nuts", "fudge"),
            ),
        ):
            result = runner.invoke(["order", *words.split()])
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertIn(f"Invalid value for '{label}'", result.stderr)
            self.assertIn(f"{rejected!r} is not one of", result.stderr)
            for choice in choices:
                self.assertIn(choice, result.stderr)
            self.assertNotIn("private", result.stderr)
            self.assertNotIn("39217", result.stderr)
        for words, defaults in (
            ("private vanilla --topping nuts", None),
            ("2 vanilla", {"toppings": ["private"]}),
            ("--topping nuts", {"scoops": (2, "private")}),
        ):
            result = runner.invoke(["order", *words.split()], default_map=defaults)
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertNotIn("private", result.stderr)
        self.assertEqual(calls, [])
        result = runner.invoke(
            ["order", "2", "vanilla", "--topping", "nuts", "--topping", "fudge"]
        )
        self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(calls, ["setup", ((2, "vanilla"), ["nuts", "fudge"])])

    def test_unmarked_choices_stay_private(self):
        def train(network: Network = Network.simple):
            self.fail("invalid choice reached the handler")

        result = hug.CliRunner(train).invoke(["--network", "private"])
        self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
        self.assertNotIn("private", result.stderr)

    def test_sensitive_choices_cannot_opt_in(self):
        for settings in (
            {"hidden": True},
            {"show_choices": False},
            {"env": "NETWORK"},
            {"prompt": True},
            {"default_factory": lambda: Network.simple},
        ):

            @hug.option(show_in_errors=True, **settings)
            def train(*, network: Network):
                self.fail("sensitive choice reached the handler")

            result = hug.CliRunner(train).invoke(["--network", "private"])
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("show_in_errors", result.stderr)
            self.assertNotIn("private", result.stderr)

        @hug.option(show_in_errors=True)
        def login(*, token: Network):
            self.fail("secret reached the handler")

        result = hug.CliRunner(login).invoke(["--token", "private"])
        self.assertEqual(result.exit_code, 2, result)
        self.assertRegex(result.stderr, "secret|show_in_errors")
        self.assertNotIn("private", result.stderr)

    def test_named_choices_preserve_binding_and_public_default_help(self):
        calls = []

        @hug.option("modes", "--mode", show_in_errors=True)
        @hug.option("network", show_in_errors=True)
        def train(
            modes: list[Literal["cpu", "gpu"]], network: Network = Network.simple
        ):
            calls.append((modes, network))

        runner = hug.CliRunner(train)
        self.assertIn("default: simple", runner.invoke(["--help"]).stdout)
        for words in (["--mode", "bad"], ["--mode", "gpu", "--network", "bad"]):
            result = runner.invoke(words)
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("'bad' is not one of", result.stderr)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["--mode", "cpu"]).exit_code, 0)
        self.assertEqual(calls, [(["cpu"], Network.simple)])

    def test_named_choices_reject_ambiguous_and_sensitive_declarations(self):
        def select(mode: Network = Network.simple):
            self.fail("invalid declaration")

        for names in (True, "", " ", (), []):
            with self.assertRaises(TypeError):
                hug.run(select, public_choices=names)
        for names in ("_mode", "mode mode", ("mode", "mode")):
            with self.assertRaises(ValueError):
                hug.run(select, public_choices=names)

        for marker in (
            hug.option("mode", env="MODE"),
            hug.option("mode", hidden=True),
            hug.option("mode", show_in_errors=True),
        ):

            @marker
            def guarded(mode: Network = Network.simple):
                self.fail("invalid declaration")

            result = hug.CliRunner(guarded, public_choices="mode").invoke(
                ["--mode", "private"]
            )
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("private", result.stderr)

        def parse(item: int):
            self.fail("not a choice")

        result = hug.CliRunner(parse, public_choices="item").invoke(["private"])
        self.assertIn("public_choices", result.stderr)
        self.assertNotIn("private", result.stderr)

    def run_script(self, command, *argv, fields, code=2):
        from contextlib import redirect_stderr
        from io import StringIO
        from unittest.mock import patch

        with (
            patch("sys.argv", ["demo", *argv]),
            redirect_stderr(StringIO()) as errors,
            self.assertRaises(SystemExit) as result,
        ):
            hug.run(command, public_choices=fields)
        self.assertEqual(result.exception.code, code, errors.getvalue())
        return errors.getvalue()

    def test_public_script_is_scoped_to_one_run(self):
        calls = []

        def train(network: Network):
            calls.append(network)

        self.assertIn("'missing'", self.run_script(train, "missing", fields="network"))
        self.assertNotIn("missing", hug.CliRunner(train).invoke(["missing"]).stderr)
        self.assertEqual(
            self.run_script(train, "conv", fields=("network",), code=0), ""
        )
        train(Network.simple)
        self.assertEqual(calls, [Network.conv, Network.simple])

    def test_runner_names_public_choices_without_changing_the_function(self):
        calls = []

        def train(
            network: Network = Network.conv, style: Literal["day", "night"] = "day"
        ):
            calls.append((network, style))

        runner = hug.CliRunner(train, public_choices="network")
        result = runner.invoke(["--network", "unlisted"])
        self.assertEqual((result.exit_code, result.stdout), (2, ""))
        self.assertIn("'unlisted'", result.stderr)
        self.assertEqual(
            result.stderr,
            hug.test.invoke(
                train, "--network", "unlisted", public_choices="network"
            ).stderr,
        )
        for private in (
            hug.test.invoke(train, "--network", "unlisted"),
            runner.invoke(["--style", "unlisted"]),
            runner.invoke([], default_map={"network": "unlisted"}),
        ):
            self.assertEqual(private.exit_code, 2, private)
            self.assertNotIn("unlisted", private.stderr + private.stdout)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["--network", "simple"]).exit_code, 0)
        train()
        self.assertEqual(calls, [(Network.simple, "day"), (Network.conv, "day")])

    def test_runner_rejects_ambiguous_public_choices(self):
        @hug.option(hidden=True)
        def train(network: Network = Network.conv):
            self.fail("invalid declaration reached the handler")

        for fields in (True, "", " ", (), []):
            with self.assertRaises(TypeError):
                hug.CliRunner(train, public_choices=fields)
        for fields in ("_secret", "network network"):
            with self.assertRaises(ValueError):
                hug.CliRunner(train, public_choices=fields)
        with self.assertRaises(TypeError):
            hug.CliRunner(hug.CLI(), public_choices="network")
        for fields in ("network", "missing"):
            result = hug.test.invoke(
                train, "--network", "unlisted", public_choices=fields
            )
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("unlisted", result.stdout + result.stderr)

    def test_more_inputs_require_explicit_public_names(self):
        def train(network: Network, style: Literal["dark", "light"]):
            self.fail("bad input reached command")

        error = self.run_script(train, "unlisted", "dark", fields="unknown")
        self.assertNotIn("unlisted", error)
        self.assertIn("Unknown public choice parameter unknown.", error)
        self.assertIn(
            "'unlisted'",
            self.run_script(train, "unlisted", "dark", fields="network style"),
        )
        self.assertNotIn(
            "unlisted", self.run_script(train, "conv", "unlisted", fields="network")
        )
        for fields in (" ", [], ()):
            with self.assertRaises(TypeError):
                hug.run(train, public_choices=fields)
        with self.assertRaises(ValueError):
            hug.run(train, public_choices="network network")

    def test_public_script_rejects_hidden_and_non_choice_inputs(self):
        @hug.option(hidden=True)
        def train(network: Network = Network.conv):
            self.fail("hidden option reached command")

        def parse(network: str):
            self.fail("not a choice")

        self.assertNotIn(
            "unlisted", self.run_script(train, "--network=unlisted", fields="network")
        )
        self.assertNotIn(
            "unlisted", self.run_script(parse, "unlisted", fields="network")
        )

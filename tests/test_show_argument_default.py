"""Exercise explicit positional default display without exposing private values."""

import unittest

import hug


class ShowArgumentDefault(unittest.TestCase):
    def test_help_and_input_precedence(self):
        def greet(name: str = "World"):
            return name

        decorated = hug.show_argument_default(
            env=("FIRST_NAME", "SECOND_NAME"), show_env=False, help="Who to greet"
        )(greet)
        self.assertIs(decorated, greet)
        self.assertEqual(greet(), "World")
        self.assertEqual(greet(name="Python"), "Python")
        runner = hug.CliRunner(greet)
        env = {"FIRST_NAME": "Private", "SECOND_NAME": "Fallback"}
        result = runner.invoke(["--help"], env=env)
        self.assertEqual(result.exit_code, 0, result)
        self.assertIn("[default: World]", result.stdout)
        self.assertIn("Who to greet", result.stdout)
        for word in ("{default}", "Private", "Fallback", *env):
            self.assertNotIn(word, result.stdout + result.stderr)
        self.assertEqual(runner.invoke([], env=env).stdout, "Private\n")
        self.assertEqual(runner.invoke(["CLI"], env=env).stdout, "CLI\n")

    def test_required_sensitive_hidden_and_unmarked(self):
        @hug.show_argument_default("target")
        @hug.show_argument_default("secret")
        @hug.show_argument_default("extra", hidden=True, help="Hidden description")
        @hug.argument("other")
        def send(
            target: str,
            secret: str = "private",
            extra: str = "concealed",
            other: str = "unmarked",
        ):
            raise AssertionError

        runner = hug.CliRunner(send)
        result = runner.invoke(["--help"])
        self.assertEqual(result.exit_code, 0, result)
        self.assertIn("target <str> [required]", result.stdout)
        self.assertIn("secret <str> (default hidden)", result.stdout)
        for word in ("Hidden description", "private", "concealed", "unmarked"):
            self.assertNotIn(word, result.stdout + result.stderr)
        self.assertEqual(runner.invoke([]).exit_code, 2)

    def test_discovery_never_calls_factory(self):
        calls = []

        def generate():
            calls.append("factory")
            return "generated"

        @hug.show_argument_default(default_factory=generate)
        def greet(name: str):
            return name

        runner = hug.CliRunner(greet)
        self.assertIn("[default: (dynamic)]", runner.invoke(["--help"]).stdout)
        self.assertEqual(runner.invoke(["--completion", "bash"]).exit_code, 0)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke([]).stdout, "generated\n")
        self.assertEqual(calls, ["factory"])

    def test_invalid_help(self):
        for value in (None, True, 0):
            with self.assertRaises(TypeError):
                hug.show_argument_default(help=value)
        for value in ("{default}", "Name {default}"):
            with self.assertRaises(ValueError):
                hug.show_argument_default(help=value)

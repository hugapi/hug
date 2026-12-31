"""Opting in to public CLI diagnostics must not publish other inputs."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import hug


def reject(value):
    raise hug.CommandError(f"Unsupported item: {value}")


class DiagnosticTests(unittest.TestCase):
    def test_group_options_are_distinct_from_misspelled_commands(self):
        calls = []

        def setup(verbose: bool = False):
            calls.append(verbose)

        def create():
            calls.append("create")

        for callback in (lambda: calls.append("setup"), setup):
            app = hug.CLI(callback=callback)
            child = hug.CLI()
            child.cli(create)
            app.include(child, name="users")
            runner = hug.CliRunner(app)
            for prefix in ([], ["users"]):
                for word, name in (("--users=private", "--users"), ("-zprivate", "-z")):
                    args = [*prefix, word]
                    result = runner.invoke(args)
                    self.assertEqual((result.exit_code, result.stdout), (2, ""))
                    self.assertIn("option", result.stderr)
                    self.assertIn("--help", result.stderr)
                    self.assertNotIn("private", result.stderr)
                    self.assertNotIn("Did you mean", result.stderr)
                    caught = runner.invoke(args, usage_errors="exception")
                    self.assertEqual(
                        (caught.exit_code, caught.stdout, caught.stderr), (1, "", "")
                    )
                    self.assertIsInstance(caught.exception, hug.UnknownOption)
                    self.assertEqual(caught.exception.option_name, name)
                    self.assertIsNone(caught.exception.__traceback__)
                    self.assertNotIn("private", repr(caught.exception))
            typo = runner.invoke(["users", "creat"])
            self.assertIn("No such command", typo.stderr)
            self.assertIn("Did you mean 'create'", typo.stderr)
            self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["--verbose", "users", "create"]).exit_code, 0)
        self.assertEqual(calls, [True, "create"])

    def test_disabled_help_is_local_and_stops_before_setup(self):
        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        @app.cli(help_option=False, aliases=("send",))
        def forward(text: str):
            calls.append(text)

        @app.cli
        def other():
            self.fail()

        runner = hug.CliRunner(app)
        for args in (["--help"], ["other", "-h"]):
            self.assertEqual(runner.invoke(args).exit_code, 0)
        for args in (
            ["forward", "--help"],
            ["send", "-h"],
            ["forward", "text", "--help=private"],
        ):
            result = runner.invoke(args)
            self.assertEqual((result.exit_code, result.stdout), (2, ""))
            self.assertIn("Unknown option", result.stderr)
            self.assertNotIn("Try", result.stderr)
            self.assertNotIn("private", result.stderr)
            result = runner.invoke(args, usage_errors="exception")
            self.assertEqual(
                (result.exit_code, result.stdout, result.stderr), (1, "", "")
            )
            self.assertIsInstance(result.exception, hug.UnknownOption)
            self.assertEqual(result.exception.option_name, args[-1].partition("=")[0])
            self.assertIsNone(result.exception.__traceback__)
            self.assertNotIn("private", repr(result.exception))
        self.assertFalse(calls)
        self.assertEqual(runner.invoke(["forward", "--", "--help"]).exit_code, 0)
        self.assertEqual(calls, ["setup", "--help"])

    def test_usage_exceptions_distinguish_parse_errors_from_handler_exits(self):
        @hug.cli(help_option=False)
        def main(number: int):
            raise SystemExit(2)

        with self.assertRaisesRegex(ValueError, "usage_errors"):
            hug.test.invoke(main, usage_errors=True)
        for word in ("--help", "-h", "--bad=private", "-zprivate"):
            result = hug.test.invoke(main, word, usage_errors="exception")
            self.assertEqual(
                (result.exit_code, result.stdout, result.stderr), (1, "", "")
            )
            self.assertIsInstance(result.exception, hug.UnknownOption)
            self.assertEqual(
                result.exception.option_name, word.removesuffix("private").rstrip("=")
            )
            self.assertNotIn("private", repr(result.exception))
            self.assertIsNone(result.exception.__traceback__)
        invalid = hug.test.invoke(main, "abc", usage_errors="exception")
        self.assertEqual((invalid.exit_code, invalid.stderr), (1, ""))
        self.assertIsInstance(invalid.exception, hug.UsageError)
        self.assertIsNone(invalid.exception.__traceback__)
        result = hug.test.invoke(main, "2", usage_errors="exception")
        self.assertEqual(result.exit_code, 2)
        self.assertIsInstance(result.exception, SystemExit)

    def test_public_parser(self):
        calls = []

        def number(value):
            if value == "bad":
                raise ValueError("internal detail")
            return int(value, 0)

        @hug.argument(parser=number, show_in_errors=True)
        def parse(value: int):
            calls.append(value)

        runner = hug.CliRunner(parse)
        result = runner.invoke(["bad"])
        self.assertEqual((result.exit_code, result.stdout), (2, ""))
        self.assertIn("'bad'", result.stderr)
        self.assertNotIn("internal detail", result.stderr)
        self.assertEqual(calls, [])
        self.assertEqual(runner.invoke(["0x2a"]).exit_code, 0)
        parse(7)
        self.assertEqual(calls, [42, 7])

    def test_public_message_escapes_controls_and_excludes_defaults(self):
        @hug.option(parser=reject, show_in_errors=True)
        def parse(*, value: str = "private"):
            self.fail("invalid input reached the handler")

        runner = hug.CliRunner(parse)
        for defaults in (None, {"value": "private override"}):
            result = runner.invoke([], default_map=defaults)
            self.assertEqual(result.exit_code, 2)
            self.assertNotIn("private", result.stderr)
            self.assertNotIn("Unsupported", result.stderr)
        result = runner.invoke(["--value", "π\x1b\x9b\u2028\u2029"])
        self.assertIn(r"Unsupported item: π\x1b\x9b\u2028\u2029", result.stderr)
        self.assertEqual(len(result.stderr.splitlines()), 1)

    def test_private_parser(self):
        @hug.argument(parser=reject)
        def parse(value: str):
            self.fail("invalid input reached the handler")

        result = hug.CliRunner(parse).invoke(["private"])
        self.assertEqual(result.exit_code, 2)
        self.assertNotIn("private", result.stderr)
        self.assertNotIn("Unsupported", result.stderr)

    def test_sensitive_sources_fail_closed(self):
        for settings in ({"hidden": True}, {"env": "DATA"}, {"prompt": True}):

            @hug.option(parser=reject, show_in_errors=True, **settings)
            def parse(*, value: str):
                self.fail("invalid plan reached the handler")

            result = hug.CliRunner(parse).invoke(["--value", "private"])
            self.assertEqual(result.exit_code, 2)
            self.assertIn("show_in_errors", result.stderr)
            self.assertNotIn("private", result.stderr)

        with self.assertRaises(TypeError):
            hug.Option(show_in_errors="yes")
        with self.assertRaises(TypeError):
            hug.cli(show_extra="yes")(parse)

    def test_extra_words(self):
        app = hug.CLI()

        @app.cli(show_extra=True)
        def report():
            self.fail("unexpected word reached the handler")

        @app.cli
        def quiet():
            self.fail("unexpected word reached the handler")

        runner = hug.CliRunner(app)
        for command in ("quiet", "report"):
            result = runner.invoke([command, "π\x1b\u2028", "private"])
            self.assertEqual((result.exit_code, result.stdout), (2, ""))
            self.assertEqual(r"π\x1b\u2028" in result.stderr, command == "report")
            self.assertNotIn("private", result.stderr)
        for word in ("token=private", "--private", "private" * 40):
            result = runner.invoke(["report", "--", word])
            self.assertEqual(result.exit_code, 2)
            self.assertNotIn("private", result.stderr)

    def test_re_registration_and_sensitive_parameters(self):
        @hug.cli(show_extra=True)
        def exposed():
            pass

        direct = hug.CliRunner(exposed).invoke(["explicit"])
        self.assertEqual(direct.exit_code, 2)
        self.assertIn("Unexpected extra argument: explicit", direct.stderr)

        app = hug.CLI()
        app.cli(show_extra=False)(exposed)

        @app.cli(show_extra=True)
        def active(token: bool = False):
            pass

        runner = hug.CliRunner(app)
        for args in (["exposed", "private"], ["active", "--token", "private"]):
            result = runner.invoke(args)
            self.assertEqual(result.exit_code, 2)
            self.assertNotIn("private", result.stderr)

    def test_help_does_not_test_parser_truthiness(self):
        class Parser:
            def __bool__(self):
                raise AssertionError

            def __call__(self, value):
                return int(value)

        @hug.argument(parser=Parser(), show_in_errors=True)
        def parse(value: int):
            pass

        self.assertEqual(hug.CliRunner(parse).invoke(["--help"]).exit_code, 0)

    def test_public_stream_paths(self):
        @hug.argument(show_in_errors=True)
        def read(value: hug.TextInput):
            return value.read()

        @hug.option(show_in_errors=True)
        def write(*, target: hug.TextOutput):
            target.write("hello")

        with TemporaryDirectory() as tmp:
            path = str(Path(tmp, "example.txt"))
            reader = hug.CliRunner(read)
            writer = hug.CliRunner(write)
            result = reader.invoke([path])
            self.assertEqual(result.exit_code, 2)
            self.assertIn(path, result.stderr)
            with patch("builtins.open", side_effect=OSError("internal detail")):
                result = writer.invoke(["--target", path])
                self.assertEqual(result.exit_code, 1)
                self.assertIn(path, result.stderr)
                self.assertIn("unknown error", result.stderr)
                self.assertNotIn("internal detail", result.stderr)
                result = writer.invoke([], default_map={"target": path})
                self.assertNotIn(path, result.stderr)
            self.assertEqual(writer.invoke(["--target", path]).exit_code, 0)
            self.assertEqual(reader.invoke([path]).stdout.strip(), "hello")

    def test_checked_public_paths_show_only_the_supplied_word(self):
        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        @app.cli
        @hug.option("--config", path="readable_file", resolve=True, show_in_errors=True)
        def read(config: Path):
            calls.append(config)

        runner = hug.CliRunner(app)
        result = runner.invoke(["read", "--config", "./"])
        self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
        self.assertIn(
            "Invalid value for '--config': file './' is a directory.", result.stderr
        )
        self.assertNotIn(str(Path.cwd()), result.stderr)
        with TemporaryDirectory() as tmp:
            file = Path(tmp, "example.txt")
            result = runner.invoke(
                ["read"], default_map={"read": {"config": str(file)}}
            )
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("does not exist", result.stderr)
            self.assertNotIn(tmp, result.stderr)
            invalid = str(file) + "\n\x1b"
            result = runner.invoke(["read", "--config", invalid])
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn(repr(invalid), result.stderr)
            self.assertEqual(len(result.stderr.splitlines()), 1)
            file.write_text("data")
            with patch("os.access", return_value=False):
                result = runner.invoke(["read", "--config", str(file)])
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("not readable", result.stderr)
            self.assertEqual(calls, [])
            result = runner.invoke(["read", "--config", str(file)])
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(calls, ["setup", file.resolve()])

    def test_checked_paths_reject_private_sources_and_hide_by_default(self):
        @hug.argument(path="readable_file")
        def read(config: Path):
            self.fail("invalid input reached handler")

        result = hug.CliRunner(read).invoke(["private/path"])
        self.assertEqual(result.exit_code, 2, result)
        self.assertNotIn("private", result.stderr)
        for settings in (
            {"env": "CONFIG"},
            {"hidden": True},
            {"prompt": "Config"},
            {"prompt": "Config", "hide_input": True},
        ):

            @hug.option(path="readable_file", show_in_errors=True, **settings)
            def private(config: Path):
                self.fail("invalid declaration reached handler")

            result = hug.CliRunner(private).invoke(["--config", "sensitive/path"])
            self.assertEqual(result.exit_code, 2, result)
            self.assertNotIn("sensitive", result.stderr)

        @hug.option(path="readable_file", show_in_errors=True)
        def fallback(config: str = "sensitive/path"):
            self.fail("fallback was used")

        result = hug.CliRunner(fallback).invoke([])
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("required command-line path", result.stderr)
        self.assertNotIn("sensitive", result.stderr)

    def test_misplaced_callback_flag(self):
        calls = []

        def setup(verbose: bool = False):
            calls.append(verbose)

        app = hug.commands(callback=setup)

        @app.cli
        def delete(user: str):
            calls.append(user)

        @app.cli
        def create(verbose: bool = False):
            calls.append(verbose)

        runner = hug.CliRunner(app)
        for flag in ("--verbose", "--no-verbose", "--verbose=private"):
            result = runner.invoke(["delete", flag, "Camila"])
            self.assertEqual((result.exit_code, result.stdout), (2, ""))
            self.assertIn("No such option: " + flag.partition("=")[0], result.stderr)
            self.assertIn("before the command name", result.stderr)
            self.assertNotIn("private", result.stderr)
        self.assertEqual(calls, [])
        for argv in (
            ["--verbose", "delete", "Camila"],
            ["delete", "--", "--verbose"],
            ["create", "--verbose"],
        ):
            result = runner.invoke(argv)
            self.assertEqual(result.exit_code, 0, result)
        self.assertEqual(calls, [True, "Camila", False, "--verbose", False, True])

    def test_integer_rejection_names_the_input_and_type(self):
        def update(age: int = 18):
            self.fail("invalid integer reached command")

        result = hug.CliRunner(update).invoke(["--age", "private"])
        self.assertEqual((result.exit_code, result.stdout), (2, ""))
        self.assertIn(
            "Invalid value for '--age': Input should be a valid integer", result.stderr
        )
        self.assertNotIn("private", result.stderr)

    def test_check_signature_is_distinct_from_internal_type_error(self):
        calls = []

        def malformed(ctx, param, first, second):
            calls.append("malformed")

        def broken(value):
            raise TypeError(value)

        def valid(value, optional=None, *, name):
            calls.append((value, name))

        for check, message in (
            (malformed, "check must accept one value"),
            (broken, "Invalid value for '--name'"),
            (valid, ""),
        ):

            @hug.option(check=check)
            def submit(name: str = ""):
                calls.append(name)

            result = hug.CliRunner(submit).invoke(["--name", "private"])
            self.assertEqual(result.exit_code, 2 if message else 0, result)
            self.assertIn(message, result.stderr)
            self.assertNotIn("private", result.stderr)
        self.assertEqual(calls, [("private", "name"), "private"])

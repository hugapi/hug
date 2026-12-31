"""A named extra-word diagnostic authorizes one literal pair only."""

import unittest

import hug


class PublicExtraOptionTests(unittest.TestCase):
    def test_terminated_pair_never_reaches_setup(self):
        calls = []
        app = hug.CLI(callback=lambda: calls.append("setup"))

        @app.cli(show_extra="--name")
        def hello(name: str = "World", formal: bool = False):
            calls.append((name, formal))

        runner = hug.CliRunner(app)
        for prefix in ([], ["--formal"]):
            result = runner.invoke(["hello", *prefix, "--", "--name", "Camila"])
            self.assertEqual((result.exit_code, result.stdout), (2, ""))
            self.assertIn("extra argument", result.stderr)
            self.assertIn("--name Camila", result.stderr)
        self.assertEqual(calls, [])
        result = runner.invoke(["hello", "--formal", "--name", "Camila"])
        self.assertEqual((result.exit_code, result.stderr), (0, ""))
        self.assertEqual(calls, ["setup", ("Camila", True)])

    def test_unapproved_words_stay_private(self):
        @hug.cli(show_extra="--name")
        def greet(name: str = "World", city: str = "Paris"):
            self.fail("unexpected input reached the handler")

        runner = hug.CliRunner(greet)
        for words in (
            ["private"],
            ["--city", "private"],
            ["--name=private"],
            ["--name", "private", "other"],
            ["other", "--name", "private"],
            ["--name", "-private"],
            ["--name", "private data"],
            ["--name", "private\n"],
            ["--name", "private\x1b"],
            ["--name", "private=value"],
            ["--name", "private" + "x" * 250],
        ):
            with self.subTest(words=words):
                result = runner.invoke(["--", *words])
                self.assertEqual((result.exit_code, result.stdout), (2, ""))
                self.assertNotIn("private", result.stderr)
                self.assertNotIn("other", result.stderr)

    def test_registration_isolation(self):
        @hug.cli(show_extra="--name")
        def hello(name: str = "World"):
            self.fail()

        args = ["--", "--name", "Camila"]
        direct = hug.CliRunner(hello).invoke(args)
        self.assertEqual((direct.exit_code, direct.stdout), (2, ""))
        self.assertIn("--name Camila", direct.stderr)

        app = hug.CLI()
        app.cli(show_extra=False)(hello)
        refused = hug.CliRunner(hello).invoke(args)
        self.assertEqual(refused.exit_code, 2)
        self.assertIn("declaring Group", refused.stderr)
        self.assertNotIn("Camila", refused.stderr)

        @app.cli(show_extra=True)
        def words(name: str = "World"):
            self.fail()

        for name in ("hello", "words"):
            result = hug.CliRunner(app).invoke([name, *args])
            self.assertEqual((result.exit_code, result.stdout), (2, ""))
            self.assertIn("Too many positional arguments", result.stderr)
            self.assertNotIn("Camila", result.stderr)
        result = hug.CliRunner(app).invoke(["words", "--", "first", "second"])
        self.assertIn("first", result.stderr)
        self.assertNotIn("second", result.stderr)

    def test_only_canonical_public_text_options(self):
        for flag in (
            "--",
            "--1",
            "--name=",
            "--a --b",
            "--na_me",
            "--name\n",
            "-n",
            "name",
            1,
            None,
        ):
            with self.subTest(flag=flag), self.assertRaises(TypeError):
                hug.cli(show_extra=flag)

        for settings in (
            {"hidden": True},
            {"show_choices": False},
            {"aliases": ("--password",)},
        ):
            with self.subTest(settings=settings):

                @hug.option("name", **settings)
                def greet(name: str = "World"):
                    self.fail()

                self.assert_rejected(greet)

        app = hug.CLI()

        @app.cli(hidden=True, show_extra="--name")
        def internal(name: str = "World"):
            self.fail()

        refused = hug.test.invoke(app, "internal", "--", "--name", "private")
        self.assertEqual(refused.exit_code, 2)
        self.assertIn("show_extra", refused.stderr)
        self.assertNotIn("private", refused.stderr)

        def sensitive(name: str = "World", token: str = ""):
            self.fail()

        @hug.option("city", hidden=True)
        def hidden(name: str = "World", city: str = ""):
            self.fail()

        def undeclared(city: str = ""):
            self.fail()

        @hug.option("--person")
        def renamed(name: str = "World"):
            self.fail()

        def number(name: int = 1):
            self.fail()

        def positional(city: str, name: str = "World"):
            self.fail()

        for command in (sensitive, hidden, undeclared, renamed, number, positional):
            with self.subTest(command=command.__name__):
                self.assert_rejected(command)

    def test_rejects_other_sources_and_conversion_before_effects(self):
        calls = []
        for settings in (
            {"env": "HELLO_NAME"},
            {"prompt": "Enter name"},
            {"parser": lambda value: calls.append(value)},
            {"default_factory": lambda: calls.append("factory")},
        ):
            with self.subTest(setting=next(iter(settings))):

                @hug.option(**settings)
                def hello(*, name: str):
                    calls.append(name)

                self.assert_rejected(hello)
                self.assertEqual(calls, [])

    def assert_rejected(self, command):
        app = hug.CLI()
        app.cli(show_extra="--name")(command)
        result = hug.CliRunner(app).invoke(
            [command.__name__, "--", "--name", "private"]
        )
        self.assertEqual((result.exit_code, result.stdout), (2, ""))
        self.assertIn("show_extra", result.stderr)
        self.assertNotIn("private", result.stderr)

"""Included CLI groups expose presentation metadata only where it applies."""

import unittest

import hug


class GroupPresentation(unittest.TestCase):
    def test_group_warnings_follow_leaf_selection(self):
        for factory in (hug.CLI, hug.commands):
            with self.subTest(factory=factory):
                self._check_selection(factory)

    def _check_selection(self, factory):
        events = []
        app = factory(callback=lambda: events.append("root"))
        settings = {
            "panel": "Maintenance",
            "deprecated": True,
            "short_help": "Manage accounts.",
            "callback": lambda: events.append("users"),
        }
        users = (
            hug.CLI("users", **settings)
            if factory is hug.CLI
            else hug.commands(name="users", **settings)
        )

        @users.cli
        def create(count: int):
            events.append(count)

        @users.cli
        def delete():
            self.fail()

        app.include(users)
        runner = hug.CliRunner(app)
        listing = runner.invoke(["--help"])
        self.assertEqual((listing.exit_code, listing.stderr), (0, ""), listing)
        self.assertIn(
            "Maintenance:\n  users  (deprecated) Manage accounts.", listing.stdout
        )
        self.assertEqual(listing.stdout.count("Maintenance:"), 1)
        self.assertNotIn("create", listing.stdout)
        for args, code in (
            (["users", "--help"], 0),
            (["users"], 2 if factory is hug.commands else 0),
            (["users", "bad"], 2),
            (["--completion", "bash"], 0),
        ):
            result = runner.invoke(args, prog_name="tool")
            self.assertEqual(result.exit_code, code, result)
            self.assertNotIn("Warning:", result.stderr)
        warning = "Warning: command group 'users' is deprecated."
        for arg, code in (("--help", 0), ("oops", 2), ("--unknown", 2), ("3", 0)):
            result = runner.invoke(["users", "create", arg])
            self.assertEqual(result.exit_code, code, result)
            self.assertNotIn(warning, result.stdout)
            self.assertEqual(result.stderr.splitlines().count(warning), 1, result)
            if code:
                self.assertIn("count" if arg == "oops" else "--unknown", result.stderr)
            else:
                self.assertEqual(result.stderr, warning + "\n")
            if arg != "3":
                self.assertEqual(events, [])
        self.assertEqual(events, ["root", "users", 3])

    def test_nested_groups_use_full_mounted_paths_even_for_aliases(self):
        app = hug.CLI()
        admin = hug.CLI("admin", deprecated=True)
        users = hug.commands(deprecated=True, panel="Accounts")

        @users.cli(aliases=("add",))
        def create():
            print("created")

        admin.include(users, name="users")
        app.include(admin)
        listing = hug.test.invoke(app, "admin", "--help")
        self.assertIn("Accounts:\n  users  (deprecated)", listing.stdout)
        self.assertEqual(listing.stderr, "")
        result = hug.test.invoke(app, "admin", "users", "add")
        self.assertEqual((result.exit_code, result.stdout), (0, "created\n"))
        self.assertCountEqual(
            result.stderr.splitlines(),
            [
                "Warning: command group 'admin' is deprecated.",
                "Warning: command group 'admin users' is deprecated.",
            ],
        )

    def test_hidden_group_does_not_publish_a_panel_or_warning(self):
        app = hug.CLI()
        users = hug.CLI(
            "users",
            hidden=True,
            panel="Maintenance",
            deprecated=True,
            short_help="Private accounts.",
        )

        @users.cli
        def create():
            self.fail()

        @app.cli
        def visible():
            self.fail()

        app.include(users)
        for args in (["--help"], ["user"], ["--completion", "bash"]):
            result = hug.test.invoke(app, *args, prog_name="tool")
            text = result.stdout + result.stderr
            self.assertIn("visible", text)
            for word in (
                "Maintenance",
                "users",
                "create",
                "Private accounts",
                "deprecated",
            ):
                self.assertNotIn(word, text)
        detail = hug.test.invoke(app, "users", "--help")
        self.assertIn("create", detail.stdout)
        self.assertEqual(detail.stderr, "")

    def test_colliding_group_sections_fail_before_any_handler_runs(self):
        for left, right in (
            ({"panel": "Maintenance"}, {"panel": "Other"}),
            ({"panel": "Maintenance"}, {}),
            ({}, {"panel": "Maintenance"}),
            ({"deprecated": True}, {}),
            ({}, {"deprecated": True}),
            ({"panel": "Maintenance", "deprecated": True}, {"panel": "Maintenance"}),
        ):
            with self.subTest(left=left, right=right):
                first = hug.CLI("users", **left)
                second = hug.CLI("users", **right)

                @first.cli
                def create():
                    self.fail()

                @second.cli
                def delete():
                    self.fail()

                app = hug.CLI()
                app.include(first)
                app.include(second)
                for args in (["--help"], ["users", "create"]):
                    result = hug.test.invoke(app, *args)
                    self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
                    self.assertIn("Conflicting command help for users", result.stderr)
                    self.assertNotIn("Warning:", result.stderr)

    def test_settings_are_validated_at_declaration(self):
        for factory in (hug.CLI, hug.commands):
            for panel in ("", "  ", "Help\nInjected", "Hidden\x1b[31m", 42):
                with (
                    self.subTest(panel=panel, factory=factory),
                    self.assertRaises(ValueError),
                ):
                    factory(name="users", panel=panel)
            for setting in (1, "false", None):
                with (
                    self.subTest(deprecated=setting, factory=factory),
                    self.assertRaises(TypeError),
                ):
                    factory(name="users", deprecated=setting)


class CommandSummary(unittest.TestCase):
    def test_summary_in_list_and_completion_only(self):
        app = hug.CLI(epilog="More commands soon.")
        events = []

        @app.cli(short_help="Shorty", help="Regular help text.", deprecated=True)
        def one():
            events.append("one")

        @app.cli(short_help="")
        def two():
            """Not a summary."""
            events.append("two")

        @app.cli(short_help="Internal", hidden=True)
        def hidden():
            events.append("hidden")

        runner = hug.CliRunner(app)
        listing = runner.invoke(["--help"])
        self.assertIn("one  (deprecated) Shorty", listing.stdout)
        self.assertIn("More commands soon.", listing.stdout)
        suggestions = runner.invoke(
            ["--completion", "zsh", "--stdin"], input="\n", prog_name="tool"
        )
        self.assertIn("Shorty", suggestions.stdout, suggestions)
        for result in (listing, suggestions):
            self.assertEqual((result.exit_code, result.stderr), (0, ""))
            for text in ("Regular help text.", "Not a summary.", "Internal"):
                self.assertNotIn(text, result.stdout)
        for name, text in (("one", "Regular help text."), ("two", "Not a summary.")):
            result = runner.invoke([name, "--help"])
            self.assertEqual((result.exit_code, result.stderr), (0, ""))
            self.assertIn(text, result.stdout)
            self.assertNotIn("Shorty", result.stdout)
        self.assertEqual(events, [])
        one()
        self.assertEqual(events, ["one"])

    def test_summary_rejects_non_text_and_multiple_lines(self):
        app = hug.CLI()
        for register in (hug.cli, app.cli):
            for value in (True, 3, "bad\nline", "bad\x1b"):
                with self.assertRaisesRegex(ValueError, "short_help"):
                    register(short_help=value)
        with self.assertRaisesRegex(TypeError, "command-specific"):
            app.cli(lambda: None, short_help="Ignored")

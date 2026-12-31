"""Exercise named command help through the installed runner."""

import os
import unittest
from unittest.mock import patch

import hug


class PlainHelp(unittest.TestCase):
    def test_epilog_is_local_to_its_group(self):
        for factory in (hug.CLI, hug.Group):
            app = factory(epilog="Root only.")
            tools = factory("tools", epilog="Tools only.")
            nested = factory(epilog="Nested only.")

            @nested.cli()
            def show():
                self.fail("help ran the command")

            tools.include(nested, name="nested")
            app.include(tools)
            runner = hug.CliRunner(app)
            pages = {
                (): "Root only.",
                ("tools",): "Tools only.",
                ("tools", "nested"): "Nested only.",
                ("tools", "nested", "show"): "",
            }
            for args, expected in pages.items():
                with self.subTest(group=factory, args=args):
                    result = runner.invoke([*args, "--help"])
                    self.assertEqual((result.exit_code, result.stderr), (0, ""), result)
                    for text in filter(None, pages.values()):
                        self.assertEqual(
                            result.stdout.count(text), int(text == expected)
                        )

    def test_reflow_is_opt_in_and_wraps_after_joining_plain_prose(self):
        for group in (hug.CLI, hug.Group):
            with self.assertRaisesRegex(TypeError, "reflow"):
                group(reflow="yes")
            for settings, separator in (({}, "\n"), ({"reflow": True}, " ")):
                app = group(cli_help="Start\nhere", epilog="See\nalso", **settings)

                @app.cli()
                def show():
                    """Show the
                    current inventory.

                    In a second
                    paragraph.

                        command a
                        command b

                    \b
                    first   example
                    second  example
                    \fPrivate notes.
                    """
                    self.fail("help invoked the command")

                runner = hug.CliRunner(app)
                root = runner.invoke("--help", env={"COLUMNS": None})
                self.assertEqual((root.exit_code, root.stderr), (0, ""), root)
                self.assertIn(f"Start{separator}here", root.stdout)
                self.assertIn(f"See{separator}also", root.stdout)
                self.assertNotIn("current inventory", root.stdout)
                detail = runner.invoke("show --help", env={"COLUMNS": None})
                self.assertEqual((detail.exit_code, detail.stderr), (0, ""), detail)
                self.assertIn(f"Show the{separator}current inventory.", detail.stdout)
                self.assertIn(f"In a second{separator}paragraph.", detail.stdout)
                self.assertIn("    command a\n    command b", detail.stdout)
                self.assertIn("first   example\nsecond  example", detail.stdout)
                self.assertNotIn("\b", detail.stdout)
                self.assertNotIn("Private", detail.stdout)
                if settings:
                    narrow = runner.invoke("show --help", env={"COLUMNS": "20"})
                    self.assertIn("  Show the current\n  inventory.", narrow.stdout)

    def test_nested_reflow_keeps_unrelated_commands_unchanged(self):
        app = hug.CLI(callback=lambda: self.fail("help ran setup"))
        team = hug.CLI("team", cli_help="Team\ntools", reflow=True)

        @team.cli(help="Add a\nmember", epilog="One\nexample")
        def add():
            self.fail("help ran command")

        @app.cli(help="Top\nlevel")
        def top():
            self.fail("help ran command")

        app.include(team)
        runner = hug.CliRunner(app)
        self.assertIn("Team tools", runner.invoke("team --help").stdout)
        detail = runner.invoke("team add --help")
        self.assertIn("Add a member", detail.stdout)
        self.assertIn("One example", detail.stdout)
        self.assertIn("Top\nlevel", runner.invoke("top --help").stdout)

    def test_description_wraps_but_examples_and_private_notes_do_not_leak(self):
        def show():
            """Display the index of books available in this collection.

            \b
            command --example a   b   c   d   e   f
            another   example

            supercalifragilisticexpialidocious
            \fPrivate notes.
            """
            self.fail("help invoked the command")

        runner = hug.CliRunner(show)
        result = runner.invoke(["--help"], env={"COLUMNS": "20"})
        self.assertEqual((result.exit_code, result.stderr), (0, ""), result)
        self.assertIn("  Display the index\n  of books", result.stdout)
        self.assertIn(
            "command --example a   b   c   d   e   f\nanother   example", result.stdout
        )
        self.assertIn("  supercalifragilist\n  icexpialidocious", result.stdout)
        self.assertNotIn("\b", result.stdout)
        self.assertNotIn("Private", result.stdout)
        for setting in (None, "0", "-20", "narrow", "9" * 5000):
            result = runner.invoke(["--help"], env={"COLUMNS": setting})
            self.assertIn(
                "Display the index of books available in this collection.",
                result.stdout,
            )
            self.assertNotIn("\b", result.stdout)

    def test_long_labels_and_usage_keep_exact_spellings(self):
        flag = "--this-is-a-very-long-option-name"
        program = "a-very-long-program-name"

        @hug.option(
            "output", flag, help="Choose a destination for the generated inventory."
        )
        def export(name: str, *, output: str):
            self.fail("help invoked the command")

        result = hug.test.invoke(
            export, "--help", prog_name=program, env={"COLUMNS": "32"}
        )
        self.assertEqual((result.exit_code, result.stderr), (0, ""), result)
        self.assertTrue(
            result.stdout.startswith(f"Usage: {program}\n  [OPTIONS] {{name}}\n")
        )
        lines = result.stdout.splitlines()
        start = next(i for i, line in enumerate(lines) if flag in line)
        self.assertNotIn("Choose", lines[start])
        self.assertTrue(lines[start + 1].startswith("    Choose a destination"))
        self.assertIn(
            "Choose a destination for the generated inventory.",
            " ".join(result.stdout.split()),
        )

    def test_summary_shortening_does_not_change_detail_or_completion(self):
        summary = "Inspect the local catalogue and show the current inventory."
        app = hug.CLI(callback=lambda: self.fail("help ran setup"))

        @app.cli(help=summary)
        def inspect():
            self.fail("help invoked the command")

        @app.cli(help="\b First sentence.")
        def marker():
            self.fail("help invoked the command")

        @app.cli(hidden=True)
        def hidden_command_with_a_very_long_name():
            self.fail("hidden command ran")

        runner = hug.CliRunner(app)
        env = {"COLUMNS": "40"}
        result = runner.invoke(["--help"], env=env)
        self.assertEqual((result.exit_code, result.stderr), (0, ""), result)
        self.assertIn("inspect  Inspect the local...", result.stdout)
        self.assertIn("marker  First sentence.", result.stdout)
        self.assertNotIn("\b", result.stdout)
        self.assertNotIn("hidden", result.stdout)
        result = runner.invoke(["inspect", "--help"], env=env)
        self.assertIn(summary, " ".join(result.stdout.split()))
        result = runner.invoke(
            ["--completion", "zsh", "--stdin"], input="\n", env=env, prog_name="tool"
        )
        self.assertIn(summary, result.stdout)

    def test_terminal_width_and_pipe_are_separate(self):
        from hug import _help_layout

        with patch.dict(os.environ, {}, clear=True), patch("sys.stdout") as stream:
            stream.isatty.return_value = True
            with patch("os.get_terminal_size", return_value=os.terminal_size((36, 24))):
                self.assertEqual(_help_layout.columns(None), 36)
                self.assertIsNone(_help_layout.columns("rich"))
                stream.isatty.return_value = False
                self.assertIsNone(_help_layout.columns(None))


class FormattedHelp(unittest.TestCase):
    def setUp(self):
        try:
            import rich.console  # noqa: F401
        except ImportError:
            self.skipTest("Install rich to test formatted sections")

    def test_nested_help_uses_nearest_markup_for_description_and_epilog(self):
        root = hug.CLI(cli_help="Keep list[str] literal.")
        tools = hug.CLI("tools", markup="rich", cli_help="[bold]Tools[/bold]")
        reports = hug.CLI("reports", epilog="See [bold]examples[/bold].")

        @reports.cli
        def show():
            self.fail("help ran the command")

        tools.include(reports)
        root.include(tools)
        runner = hug.CliRunner(root)
        self.assertIn("list[str]", runner.invoke(["--help"]).stdout)
        page = runner.invoke(["tools", "--help"])
        self.assertIn("Tools", page.stdout)
        self.assertNotIn("[bold]", page.stdout)
        nested = runner.invoke(["tools", "reports", "--help"])
        self.assertIn("See examples.", nested.stdout)
        self.assertNotIn("[bold]", nested.stdout)

    def test_rich_reflows_opening_only_and_markdown_keeps_its_structure(self):
        for mode in ("rich", "markdown"):
            app = hug.CLI(markup=mode, reflow=True)

            @app.cli(epilog="First line\nNext line")
            def show():
                """An opening
                sentence.

                Another
                paragraph.
                """
                self.fail("help ran command")

            result = hug.test.invoke(app, "show", "--help", env={"COLUMNS": "80"})
            self.assertEqual((result.exit_code, result.stderr), (0, ""), result)
            self.assertIn("An opening sentence.", result.stdout)
            join = "\n" if mode == "rich" else " "
            self.assertIn(f"Another{join}paragraph.", result.stdout)
            self.assertIn(f"First line{join}Next line", result.stdout)

    def test_only_frame_sections_that_fit(self):
        for mode in ("rich", "markdown"):
            app = hug.CLI(markup=mode)

            @app.cli
            @hug.argument(metavar="[red]long_argument_name[/red]")
            def show(value: str):
                self.fail("Help invoked the command")

            runner = hug.CliRunner(app)
            for width in (20, 100):
                with self.subTest(mode=mode, width=width):
                    env = {"COLUMNS": str(width)}
                    listing = runner.invoke(["--help"], env=env)
                    self.assertEqual(listing.exit_code, 0, listing)
                    self.assertIn("show", listing.stdout)
                    if width == 100:
                        self.assertIn("╭─ Commands", listing.stdout)
                    result = runner.invoke(["show", "--help"], env=env)
                    self.assertEqual((result.exit_code, result.stderr), (0, ""))
                    self.assertIn("[red]long_argument_name[/red]", result.stdout)
                    self.assertIn("-h, --help", result.stdout)
                    self.assertNotIn("\x1b", result.stdout)
                    if width == 20:
                        self.assertIn("Arguments:", result.stdout)
                        self.assertNotIn("╭", result.stdout)
                    else:
                        self.assertIn("╭─ Arguments", result.stdout)
                        self.assertIn("╭─ Options", result.stdout)

    def test_cell_width_and_literal_headings(self):
        from hug import _help_layout

        with patch.dict(os.environ, {"COLUMNS": "20"}):
            label = "界" * 9
            self.assertEqual(
                _help_layout.section("Wide", [label], "rich"), f"\nWide:\n{label}"
            )
            heading = "[b]files[/b]"
            self.assertIn(heading, _help_layout.section(heading, ["file"], "rich"))
            with patch("sys.stdout", spec=["encoding", "isatty", "fileno"]) as stream:
                stream.encoding = "ascii"
                stream.isatty.return_value = False
                self.assertEqual(
                    _help_layout.section("Files", ["-f"], "rich"), "\nFiles:\n-f"
                )

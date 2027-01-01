"""Composable hug.run launcher, explicit commands() setup and pruned surface."""

import io
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from enum import StrEnum
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from unittest.mock import patch

import hug


class Flavor(StrEnum):
    vanilla = "vanilla"
    chocolate = "chocolate"


class ComposableLauncher(unittest.TestCase):
    def invoke_run(self, command, *, status=0, **settings):
        out, err = io.StringIO(), io.StringIO()
        with (
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as stopped,
        ):
            hug.run(command, **settings)
        self.assertEqual(stopped.exception.code, status, err.getvalue())
        return out.getvalue(), err.getvalue()

    def test_explicit_argv_public_choices_positional_collections_and_rich_compose(self):
        calls = []

        def order(
            items: list[Path],
            flavor: Flavor = Flavor.vanilla,
            size: Literal["small", "large"] = "small",
            note: str = "",
        ):
            r"""Prepare a [bold]frozen[/bold] order for list\[Path]."""
            calls.append((items, flavor, size, note))
            print(f"{size} {flavor.value}: {len(items)}")

        settings = {
            "positional_collections": True,
            "public_choices": ("flavor",),
            "markup": "rich",
        }

        # Valid dispatch with explicit argv (never reads sys.argv).
        with patch.object(sys, "argv", ["ignored.py", "--bad-from-sys-argv"]):
            out, err = self.invoke_run(
                order,
                argv=["a.txt", "b.txt", "--flavor", "chocolate", "--size", "large"],
                **settings,
            )
        self.assertEqual((out, err), ("large chocolate: 2\n", ""))
        self.assertEqual(
            calls, [([Path("a.txt"), Path("b.txt")], Flavor.chocolate, "large", "")]
        )

        # Public choice is quoted; unnamed choice and note stay private; handler is skipped.
        out, err = self.invoke_run(
            order,
            argv=["secret.txt", "--flavor", "mint", "--note", "private-note"],
            status=2,
            **settings,
        )
        self.assertEqual(out, "")
        self.assertIn("'mint' is not one of", err)
        self.assertIn("vanilla", err)
        self.assertIn("chocolate", err)
        self.assertNotIn("private-note", err)
        self.assertNotIn("secret.txt", err)

        # Unlisted choice parameter stays private.
        out, err = self.invoke_run(
            order,
            argv=["a.txt", "--size", "huge-secret"],
            status=2,
            **settings,
        )
        self.assertEqual(out, "")
        self.assertNotIn("huge-secret", err)
        self.assertEqual(len(calls), 1)

        # Rich help formatting works (or reports missing rich cleanly if absent).
        try:
            import rich  # noqa: F401
        except ImportError:
            _, err = self.invoke_run(order, argv=["--help"], status=2, **settings)
            self.assertIn("rich", err.lower())
        else:
            out, err = self.invoke_run(order, argv=["--help"], status=0, **settings)
            self.assertEqual(err, "")
            self.assertIn("frozen", out)
            self.assertNotIn("[bold]", out)
            self.assertIn("list[Path]", out)
            self.assertIn("{items}...", out)

        # Runner and one-shot test helper match hug.run output verbatim.
        runner = hug.CliRunner(order, **settings)
        run_err = self.invoke_run(
            order, argv=["a.txt", "--flavor", "mint"], status=2, **settings
        )[1]
        runner_res = runner.invoke(["a.txt", "--flavor", "mint"])
        once_res = hug.test.invoke(order, "a.txt", "--flavor", "mint", **settings)
        self.assertEqual(runner_res.exit_code, 2)
        self.assertEqual(runner_res.stderr, run_err)
        self.assertEqual(once_res.stderr, run_err)

        # Plain Python call remains completely ordinary.
        direct_out = io.StringIO()
        with redirect_stdout(direct_out):
            order([Path("c.txt")], Flavor.vanilla, "small", "direct")
        self.assertEqual(direct_out.getvalue(), "small vanilla: 1\n")
        self.assertEqual(calls[1], ([Path("c.txt")], Flavor.vanilla, "small", "direct"))

    def test_single_script_subprocess_matches_runner(self):
        with TemporaryDirectory() as tmp:
            script = Path(tmp) / "serve.py"
            script.write_text(
                """from enum import StrEnum
import hug


class Flavor(StrEnum):
    vanilla = "vanilla"
    chocolate = "chocolate"


def serve(flavor: Flavor = Flavor.vanilla):
    \"\"\"Serve [bold]gelato[/bold].\"\"\"
    print(flavor.value)


if __name__ == "__main__":
    hug.run(serve, public_choices="flavor", markup="rich")
""",
                encoding="utf-8",
            )
            bad = subprocess.run(
                [sys.executable, str(script), "--flavor", "mint"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bad.returncode, 2)
            self.assertEqual(bad.stdout, "")
            self.assertIn("'mint' is not one of", bad.stderr)
            ok = subprocess.run(
                [sys.executable, str(script), "--flavor", "chocolate"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ok.returncode, 0)
            self.assertEqual(ok.stdout, "chocolate\n")

    def test_run_rejects_unsupported_combinations_early(self):
        def greet(name: str = "Ada"):
            print(name)

        @hug.cli(markup="markdown")
        def md(name: str = "Ada"):
            print(name)

        app = hug.CLI()
        app.cli(greet)

        # Explicit argv works for Group/CLI too.
        out, err = self.invoke_run(app, argv=["greet", "--name", "Lin"])
        self.assertEqual((out, err), ("Lin\n", ""))

        # Standalone-only settings are rejected early for a Group/CLI.
        for bad in (
            {"positional_collections": True},
            {"public_choices": "name"},
            {"markup": "rich"},
        ):
            with self.assertRaises(TypeError):
                hug.run(app, **bad)
            with self.assertRaises(TypeError):
                hug.CliRunner(app, **bad)

        # Invalid argv or option types are rejected early.
        for bad_argv in ("Ada", b"Ada", [123], 42):
            with self.assertRaises(TypeError):
                hug.run(greet, argv=bad_argv)
        for bad_choices in (True, False, "", "   ", (), [], ["name", 1]):
            with self.assertRaises(TypeError):
                hug.run(greet, public_choices=bad_choices)
        for bad_choices in ("_secret", "a a", ("a", "a"), "not-an-id"):
            with self.assertRaises(ValueError):
                hug.run(greet, public_choices=bad_choices)
        with self.assertRaises(ValueError):
            hug.run(greet, markup="html")
        with self.assertRaises(TypeError):
            hug.run(greet, positional_collections="yes")

        # Conflicting markup on a decorated function fails cleanly.
        _, err = self.invoke_run(md, argv=["--help"], status=2, markup="rich")
        self.assertIn("Markdown", err)

    def test_commands_rejects_ambiguous_positional_callable(self):
        def greet(name: str):
            print(f"Hello {name}")

        def setup(verbose: bool = False):
            if verbose:
                hug.echo("ready", err=True)

        with self.assertRaisesRegex(TypeError, r"callback=|commands="):
            hug.commands(greet)
        with self.assertRaises(TypeError):
            hug.commands(123)

        # Positional string names the group, matching CLI("users") and Group("users").
        # The name counts once the group is inside another one.
        named = hug.commands("users")
        named.cli(greet)
        outer = hug.CLI()
        outer.include(named)
        for group, words in ((named, []), (outer, ["users"])):
            self.assertEqual(
                hug.CliRunner(group).invoke([*words, "greet", "Ada"]).stdout,
                "Hello Ada\n",
            )

        # Explicit callback= and commands=[...] are unambiguous.
        app = hug.commands(callback=setup, commands=[greet])
        res = hug.CliRunner(app).invoke(["--verbose", "greet", "Ada"])
        self.assertEqual(
            (res.exit_code, res.stdout, res.stderr), (0, "Hello Ada\n", "ready\n")
        )

    def test_pruned_experiment_names_are_removed(self):
        removed = (
            "run_args",
            "run_public_choices",
            "run_rich",
            "debug_with_context",
            "Flag",
            "show_argument_default",
            "show_in_errors",
        )
        for name in removed:
            self.assertNotIn(name, hug.__all__)
            self.assertFalse(hasattr(hug, name), name)
        self.assertFalse(hasattr(hug, "run_if_main"))


if __name__ == "__main__":
    unittest.main()

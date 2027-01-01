"""Check shell adapters against an installed native executable, without Python on Tab."""

import json
import os
import shutil
import subprocess
import sysconfig
import tempfile
import unittest
from pathlib import Path
from typing import Annotated, Literal

import hug


class ShellCompletion(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.binary = Path(
            os.environ.get(
                "HUG_BIN",
                Path(sysconfig.get_path("scripts"))
                / ("hug.exe" if os.name == "nt" else "hug"),
            )
        ).resolve()
        self.env = dict(
            os.environ,
            PATH=os.pathsep.join([str(self.binary.parent), os.environ["PATH"]]),
            HUG_PYTHON=str(self.root / "missing"),
        )
        (self.root / "file.py").write_text(
            'from pathlib import Path\nPath("imported").touch()\nfrom typing import Literal\ndef quote(*, speed: Literal["slow","fast"]): ...\n'
        )
        (self.root / "data.csv").touch()
        (self.root / "data;unsafe").touch()
        self.group, self.users = hug.Group(), hug.Group("users")
        self.group.include(self.users)

        @self.users.cli("list", aliases=("ls",))
        def select(
            file: Path,
            speed: Annotated[
                Literal["slow", "fast", "$(echo unsafe)"], hug.Option("-s")
            ] = "slow",
            source: Annotated[str, hug.Option(path=True)] = "",
        ):
            self.fail("Completion invoked application code")

    def check_shell(self, shell, executable, args, extension, body):
        if not shutil.which(executable):
            self.skipTest(f"{executable} unavailable")
        app = hug.CliRunner(self.group).invoke(
            ["--completion", shell], prog_name="inventory"
        )
        self.assertEqual(app.exit_code, 0, app)
        native = subprocess.check_output(
            [self.binary, "completion", shell],
            cwd=self.root,
            env=self.env,
            text=True,
            timeout=10,
        )
        script = self.root / ("test." + extension)
        script.write_text(native + "\n" + app.stdout + "\n" + body)
        proc = subprocess.run(
            [executable, *args, str(script)],
            check=False,
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        first = "run"
        if shell in ("fish", "zsh"):
            first += "\tRun a command with positional arguments and named options"
        self.assertEqual(
            proc.stdout.splitlines(),
            [first, "users", "fast", "data.csv", "data.csv"],
            proc,
        )
        self.assertFalse((self.root / "imported").exists())

    def test_bash(self):
        self.check_shell(
            "bash",
            "bash",
            ["--noprofile", "--norc"],
            "bash",
            r"""
check() {
    COMP_WORDS=("$@")
    COMP_CWORD=$(($#-1))
    if [[ $1 == hug ]]; then _hug_complete; else _hug_inventory; fi
    printf '%s\n' "${COMPREPLY[@]}"
}
check hug ru
check inventory us
check inventory users ls --speed = f
check inventory users list --source data
check inventory users list data
""",
        )

    def test_fish(self):
        self.check_shell(
            "fish",
            "fish",
            ["-N"],
            "fish",
            r"""
complete -C "hug ru"
complete -C "inventory us"
complete -C "inventory users ls -s f"
complete -C "inventory users list --source data"
complete -C "inventory users list data"
""",
        )

    def test_powershell(self):
        self.check_shell(
            "powershell",
            "pwsh",
            ["-NoProfile", "-File"],
            "ps1",
            r"""
foreach ($line in @('hug ru','inventory us','inventory users ls -s f','inventory users list --source data','inventory users list data')) {
    (TabExpansion2 $line $line.Length).CompletionMatches.CompletionText
}
""",
        )

    @unittest.skipUnless(shutil.which("pwsh"), "pwsh unavailable")
    def test_powershell_assignment_replacement_range(self):
        @hug.option(suggest=["alpine", "alps"])
        def image(name: str):
            self.fail("Completion invoked application code")

        export = hug.CliRunner(image).invoke(
            ["--completion", "powershell"], prog_name="image"
        )
        self.assertEqual(export.exit_code, 0, export)
        script = self.root / "assignment.ps1"
        script.write_text(
            r"""
$ErrorActionPreference = 'Stop'
function Register-ArgumentCompleter {
    param([switch]$Native, $CommandName, [scriptblock]$ScriptBlock)
    $script:adapter = $ScriptBlock
    Microsoft.PowerShell.Core\Register-ArgumentCompleter @PSBoundParameters
}
"""
            + export.stdout
            + r"""
$line = 'image --name='
$ast = [System.Management.Automation.Language.Parser]::ParseInput($line, [ref]$null, [ref]$null)
$cmd = $ast.EndBlock.Statements[0].PipelineElements[0]
if (@(& $adapter '=' $cmd $line.Length).Count) { throw 'Replaced the separator' }
(TabExpansion2 $line $line.Length).CompletionMatches.CompletionText
$line = 'image --name=alpi'
(TabExpansion2 $line $line.Length).CompletionMatches.CompletionText
# A stand-alone equals sign must still reach the engine as literal data.
function hug { $input | Select-Object -Last 1 | Write-Host }
$line = 'image --name ='
$ast = [System.Management.Automation.Language.Parser]::ParseInput($line, [ref]$null, [ref]$null)
& $adapter '=' $ast.EndBlock.Statements[0].PipelineElements[0] $line.Length
""",
            encoding="utf-8",
        )
        result = subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-File", str(script)],
            check=False,
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual((result.returncode, result.stderr), (0, ""), result)
        self.assertEqual(
            result.stdout.splitlines(),
            ["--name=alpine", "--name=alps", "--name=alpine", "="],
        )

    def test_zsh(self):
        # Supply the completion widget's inputs and record the compadd arguments.
        self.check_shell(
            "zsh",
            "zsh",
            ["-f", "-c", 'compdef() { :; }; source "$1"', "test"],
            "zsh",
            r"""
compadd() {
    if [[ $1 == -d ]]; then
        [[ $2 == labels && $3 == -- && $# == 4 && $labels[1] == "$4 -- "* ]] || exit 1
        printf '%s\t%s\n' "$4" "${labels[1]#* -- }"
    else
        [[ $1 == -- ]] || exit 1
        shift
        print -rl -- "$@"
    fi
}
check() {
    words=("$@")
    CURRENT=$#
    PREFIX=$words[-1]
    if [[ $1 == hug ]]; then _hug_hug; else _hug_inventory; fi
}
check hug ru
check inventory us
check inventory users ls -s f
check inventory users list --source data
check inventory users list data
""",
        )

    def test_command_tree_can_complete_with_only_the_installed_app(self):
        app = hug.CLI()
        users = hug.CLI("users")

        @users.cli("list", aliases=("ls",))
        def show():
            """View users!\fPrivate notes."""
            self.fail("completion must not dispatch")

        @users.cli(help_option=False)
        def ping():
            self.fail("completion must not dispatch")

        @users.cli(hidden=True)
        def hidden():
            self.fail("completion must not dispatch")

        @app.cli
        def status():
            """$(echo unsafe)"""
            self.fail("completion must not dispatch")

        app.include(users)
        runner = hug.CliRunner(app)
        for shell in ("bash", "zsh", "fish", "powershell"):
            result = runner.invoke(["--completion", shell], prog_name="user-tool")
            self.assertEqual(result.exit_code, 0, result)
            for public in ("users", "list", "ls", "ping", "status", "View users!"):
                self.assertIn(public, result.stdout)
            for excluded in ("Private", "unsafe", "hidden", "hug completion --stdin"):
                self.assertNotIn(excluded, result.stdout)

        bash = shutil.which("bash")
        if bash:
            script = runner.invoke(["--completion", "bash"], prog_name="user-tool")
            proc = subprocess.run(
                [
                    bash,
                    "--noprofile",
                    "--norc",
                    "-c",
                    script.stdout
                    + r"""
check() {
    COMP_WORDS=(user-tool "$@")
    COMP_CWORD=$#
    _hug_user_tool
    printf '<%s>\n' "${COMPREPLY[*]}"
}
check ''
check users l
check users ls --h
check users ping ''
check users L
check users '*'
check users hidden ''
check users ls extra ''
""",
                ],
                cwd=self.root,
                env={"PATH": str(self.root)},
                capture_output=True,
                text=True,
                timeout=10,
                check=True,
            )
            self.assertEqual(proc.stderr, "")
            self.assertEqual(
                proc.stdout.splitlines(),
                [
                    "<status users>",
                    "<list ls>",
                    "<--help>",
                    "<>",
                    "<>",
                    "<>",
                    "<>",
                    "<>",
                ],
            )

        @app.cli
        def find(query: str):
            self.fail("completion must not dispatch")

        dynamic = runner.invoke(["--completion", "bash"], prog_name="user-tool")
        self.assertEqual(dynamic.exit_code, 0, dynamic)
        self.assertIn("hug completion --stdin", dynamic.stdout)

    @unittest.skipUnless(shutil.which("zsh"), "requires Zsh")
    def test_command_tree_omits_labels_for_undocumented_commands(self):
        app = hug.CLI()

        @app.cli
        def create():
            self.fail("completion must not dispatch")

        script = hug.CliRunner(app).invoke(
            ["--completion", "zsh"], prog_name="inventory"
        )
        self.assertEqual(script.exit_code, 0, script)
        proc = subprocess.run(
            [
                shutil.which("zsh"),
                "-f",
                "-c",
                'compdef() { :; }\ncompadd() { print -rl -- "$@"; }\n'
                + script.stdout
                + "\nwords=(inventory '')\nCURRENT=2\nPREFIX=\n_hug_inventory",
            ],
            cwd=self.root,
            env={"PATH": str(self.root)},
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        self.assertEqual(proc.stdout.splitlines(), ["--", "create"])
        self.assertFalse(proc.stderr)

    def test_bare_export_uses_only_the_login_shell_name(self):
        def greet(name: str):
            self.fail("Completion invoked application code")

        def export(app, hint, *args):
            return hug.CliRunner(app).invoke(
                ["--completion", *args],
                prog_name="inventory",
                env={"SHELL": hint, "HOME": str(self.root)},
            )

        marker = self.root / "ran"
        fake = self.root / "bash"
        fake.write_text(f"#!/bin/sh\ntouch '{marker}'\n")
        fake.chmod(0o700)
        before = set(self.root.iterdir())
        for app in (self.group, greet):
            for shell in (
                "bash",
                "zsh",
                "fish",
                "powershell",
                "pwsh",
                "pwsh.exe",
                "powershell.exe",
            ):
                name = "powershell" if shell.startswith("p") else shell
                explicit = export(app, "private", name)
                inferred = export(app, str(self.root / shell))
                self.assertEqual(explicit.exit_code, 0, explicit)
                self.assertTrue(explicit.stdout)
                self.assertEqual(export(app, "private", shell).stdout, explicit.stdout)
                self.assertEqual(
                    (inferred.exit_code, inferred.stdout, inferred.stderr),
                    (0, explicit.stdout, ""),
                )
            for hint in ("", "private", "private/bash -x", "bash\n"):
                failed = export(app, hint)
                self.assertEqual((failed.exit_code, failed.stdout), (2, ""))
                self.assertIn("SHELL", failed.stderr)
                self.assertNotIn("private", failed.stderr)
            self.assertEqual(export(app, "bash", "--stdin").exit_code, 2)
        disabled = hug.CLI(completion=False)
        disabled.cli(greet)
        self.assertEqual(export(disabled, "bash").exit_code, 2)
        self.assertEqual(set(self.root.iterdir()), before)

    @unittest.skipUnless(os.name == "posix", "POSIX autoload directories")
    def test_user_completion_install_is_explicit_and_non_destructive(self):
        profile = self.root / ".bashrc"
        profile.write_text("keep")
        fake = self.root / "bash"
        fake.write_text("#!/bin/sh\ntouch ran\n")
        fake.chmod(0o700)
        env = {
            "HOME": str(self.root),
            "SHELL": str(fake),
            "XDG_DATA_HOME": "",
            "XDG_CONFIG_HOME": str(self.root / "settings"),
            "BASH_COMPLETION_USER_DIR": "",
        }
        runner = hug.CliRunner(self.group)

        def invoke(*words):
            return runner.invoke(list(words), prog_name="inventory", env=env)

        for shell, path, args in (
            ("bash", ".local/share/bash-completion/completions/inventory", ()),
            ("fish", "settings/fish/completions/inventory.fish", ("fish",)),
            ("zsh", ".zfunc/_hug-inventory", ("zsh",)),
            ("powershell", ".config/powershell/completions/inventory.ps1", ("pwsh",)),
        ):
            target = self.root / path
            expected = invoke("--completion", shell)
            self.assertEqual(expected.exit_code, 0)
            self.assertFalse(target.exists())
            result = invoke("--install-completion", *args)
            self.assertEqual((result.exit_code, result.stderr), (0, ""), result)
            self.assertIn(str(target), result.stdout)
            if shell == "zsh":
                self.assertIn('fpath+=("$HOME/.zfunc")', result.stdout)
                self.assertEqual(
                    target.read_text(),
                    f'#compdef inventory\n{expected.stdout}_hug_inventory "$@"\n',
                )
            else:
                self.assertEqual(target.read_text(), expected.stdout)
            if shell == "powershell":
                self.assertIn(f'. "$HOME/{path}"', result.stdout)
            self.assertEqual(target.stat().st_mode & 0o077, 0)
            identity = target.stat().st_ino
            self.assertEqual(invoke("--install-completion", *args).exit_code, 0)
            self.assertEqual(target.stat().st_ino, identity)
            target.write_text("other")
            denied = invoke("--install-completion", *args)
            self.assertEqual((denied.exit_code, denied.stdout), (2, ""))
            self.assertEqual(target.read_text(), "other")
            target.unlink()
            target.symlink_to(profile)
            self.assertEqual(invoke("--install-completion", *args).exit_code, 2)
            self.assertEqual(list(target.parent.iterdir()), [target])
        self.assertEqual(profile.read_text(), "keep")
        self.assertFalse((self.root / "ran").exists())

    def test_disabled_help_is_omitted_only_for_the_selected_command(self):
        app = hug.CLI()

        @app.cli(help_option=False)
        def forward(force: bool = False):
            self.fail()

        @app.cli
        def show():
            self.fail()

        for name, expected in (("forward", False), ("show", True)):
            result = hug.test.invoke(
                app,
                "--completion",
                "bash",
                "--stdin",
                prog_name="tool",
                input=f"{name}\n--\n",
            )
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual("--help" in result.stdout.splitlines(), expected)
            if not expected:
                self.assertIn("--force", result.stdout.splitlines())

    def test_completion_install_denials_leave_the_filesystem_alone(self):
        def main(name: str):
            self.fail("Unexpected dispatch")

        def conflicting(install_completion: bool = False):
            self.fail("Unexpected dispatch")

        disabled = hug.CLI(completion=False)
        disabled.cli(main)
        link = self.root / "config"
        if os.name == "posix":
            link.symlink_to(self.root, target_is_directory=True)
        env = {
            "HOME": str(self.root),
            "SHELL": "private",
            "XDG_DATA_HOME": "",
            "BASH_COMPLETION_USER_DIR": "",
            "XDG_CONFIG_HOME": str(link),
        }
        before = set(self.root.rglob("*"))
        for app, args in (
            (main, []),
            (main, ["fish"]),
            (main, ["bash", "--stdin"]),
            (main, ["xshell"]),
            (main, ["zsh", "--stdin"]),
            (main, ["powershell", "--stdin"]),
            (disabled, ["bash"]),
            (conflicting, ["bash"]),
        ):
            result = hug.CliRunner(app).invoke(
                ["--install-completion", *args], prog_name="inventory", env=env
            )
            self.assertEqual((result.exit_code, result.stdout), (2, ""), result)
            self.assertTrue(result.stderr)
            self.assertNotIn("private", result.stderr)
            self.assertEqual(set(self.root.rglob("*")), before)
        with self.assertRaises(ValueError):
            hug.Option("--install-completion")

    def test_public_descriptions_are_inert(self):
        for invalid in (
            "/",
            "a//b",
            ("tag", "private\ntext"),
            ("ok", "$(echo bad)"),
            ("tag", "x" * 241),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                hug.Option(suggest=[invalid])

        @self.users.cli
        def fetch(
            image: Annotated[
                str,
                hug.Option(
                    suggest=[("alpine:latest", "Latest: stable"), ("org/app:dev", "")]
                ),
            ],
        ):
            """Fetch an image.\fPrivate notes."""
            self.fail("Completion invoked application code")

        @self.users.cli
        def notes():
            """\fPrivate notes."""
            self.fail("Completion invoked application code")

        app = hug.CliRunner(self.group).invoke(
            ["--completion", "bash"], prog_name="inventory"
        )
        self.assertEqual(app.exit_code, 0, app)
        self.assertIn("Fetch an image.", app.stdout)
        self.assertNotIn("Private", app.stdout)
        self.assertIn("Latest: stable", app.stdout)
        if not shutil.which("bash"):
            self.skipTest("bash unavailable")
        proc = subprocess.run(
            ["bash", "--noprofile", "--norc"],
            check=False,
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
            input=app.stdout
            + r"""
COMP_WORDBREAKS=:
for suffix in '' la; do
    COMP_WORDS=(inventory users fetch --image alpine :)
    if [[ $suffix ]]; then COMP_WORDS+=("$suffix"); fi
    COMP_CWORD=$((${#COMP_WORDS[@]}-1))
    _hug_inventory
    printf '%s\n' "${COMPREPLY[@]}"
done
""",
        )
        self.assertEqual(proc.returncode, 0, proc)
        self.assertEqual(proc.stdout.splitlines(), ["latest", "latest"], proc)

    @unittest.skipUnless(shutil.which("bash"), "bash unavailable")
    def test_generated_stem_completion_needs_no_app_or_output_file(self):
        @hug.option("name", suggest_stem="output")
        def save(*, output: hug.TextOutput, name: str):
            self.fail("completion dispatched the command")

        exported = hug.test.invoke(save, "--completion", "bash", prog_name="save")
        self.assertEqual(exported.exit_code, 0, exported)
        result = subprocess.run(
            ["bash", "--noprofile", "--norc"],
            check=False,
            cwd=self.root,
            env=self.env,
            input=exported.stdout
            + r"""
COMP_WORDS=(save --output = report.txt --name re)
COMP_CWORD=5
_hug_save
printf '%s\n' "${COMPREPLY[@]}"
""",
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(
            (result.returncode, result.stdout, result.stderr), (0, "report\n", "")
        )
        self.assertFalse((self.root / "report.txt").exists())


class CompletionQueryTests(unittest.TestCase):
    def test_diagnostic_is_opt_in_and_only_receives_public_matches(self):
        calls = []
        app = hug.commands(callback=lambda: calls.append("setup"))

        def report(args, incomplete, ctx, *, param):
            calls.append(
                (ctx.info_name, ctx.command, ctx.shell, param.name, incomplete, args)
            )
            print(f"prefix={incomplete}")

        @app.cli
        @hug.option(
            "name",
            short="-n",
            suggest=[("Camila", "Reader"), ("Carlos", "Writer")],
            on_suggest=report,
        )
        def invite(name: str = "World", secret: str = "private"):
            calls.append(name)

        def invoke(*args, frame=""):
            return hug.test.invoke(app, *args, input=frame, prog_name="team")

        for args in (["invite", "--help"], ["--completion", "zsh"]):
            result = invoke(*args)
            self.assertEqual(result.exit_code, 0, result)
            self.assertNotIn("diagnostic", result.stdout)
            self.assertNotIn("private", result.stdout)
        self.assertFalse(calls)
        query = ("--completion", "zsh", "--stdin")
        for frame in (
            "invite\n--name\nunknown\n",
            "invite\n--unknown\n--name\nCa\n",
            "invite\n--secret\nCa\n",
            "invite\n--name\n--name\nCa\n",
            "invite\n--name\nCa\x1b[0m\n",
            "invite\nunexpected\n--name\nC\n",
        ):
            result = invoke(*query, frame=frame)
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(result.stderr, "")
            self.assertFalse(calls)

        for ending in ("--name\nCa", "--name=Ca", "-n\nCa"):
            result = invoke(
                *query, frame=f"invite\n--secret\nprivate\n--name\nprevious\n{ending}\n"
            )
            self.assertEqual(result.exit_code, 0, result)
            prefix = "--name=" if "=" in ending else ""
            self.assertEqual(
                result.stdout, f"{prefix}Camila\tReader\n{prefix}Carlos\tWriter\n"
            )
            self.assertEqual(result.stderr, "prefix=Ca\n")
            self.assertEqual(calls, [("team", ("invite",), "zsh", "name", "Ca", [])])
            calls.clear()
        self.assertEqual(invoke("invite").exit_code, 0)
        self.assertEqual(calls, ["setup", "World"])

    def test_positional_diagnostic_failure_is_private(self):
        seen = []

        def report(param, incomplete):
            seen.append((param.name, incomplete))
            raise RuntimeError("private diagnostic detail")

        @hug.argument(suggest=["Emma"], on_suggest=report)
        def greet(name: str):
            self.fail("diagnostic ran the command")

        result = hug.test.invoke(greet, "--completion", "bash", "--stdin", input="E\n")
        self.assertEqual((result.exit_code, result.stdout), (1, ""))
        self.assertIn("Completion diagnostic failed", result.stderr)
        self.assertNotIn("private", result.stderr)
        self.assertEqual(seen, [("name", "E")])

    def test_invalid_diagnostics_fail_before_dispatch(self):
        def report(ctx, args, incomplete, val2):
            self.fail("invalid diagnostic ran")

        async def later(ctx):
            pass

        with self.assertRaisesRegex(TypeError, "Unknown on_suggest parameters: val2"):
            hug.Option(suggest=["Ada"], on_suggest=report)
        with self.assertRaises(TypeError):
            hug.Argument(suggest=["Ada"], on_suggest=later)

        def check(incomplete):
            self.fail("diagnostic ran")

        with self.assertRaises(ValueError):
            hug.Option(on_suggest=check)
        with self.assertRaises(ValueError):
            hug.Option(suggest=["Ada"], trace_suggestions=True, on_suggest=check)
        for settings in (
            {"env": "NAME"},
            {"names": ("--password",)},
            {"prompt": True},
            {"hidden": True},
            {"show_choices": False},
        ):

            @hug.option(suggest=["Ada"], on_suggest=check, **settings)
            def invite(name: str):
                self.fail("invalid command ran")

            result = hug.test.invoke(
                invite, "--completion", "bash", "--stdin", input="A\n"
            )
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("on_suggest", result.stderr)

    def test_registered_command_cannot_be_a_diagnostic(self):
        calls = []
        app = hug.CLI()

        @app.cli
        def report(incomplete: str):
            calls.append(incomplete)

        @app.cli
        @hug.argument(suggest=["Ada"], on_suggest=report)
        def invite(name: str):
            calls.append(name)

        result = hug.test.invoke(
            app,
            "--completion",
            "bash",
            "--stdin",
            input="invite\nA\n",
            prog_name="people",
        )
        self.assertEqual(result.exit_code, 2, result)
        self.assertIn("separate diagnostic", result.stderr)
        self.assertFalse(calls)

    def test_diagnostic_cannot_reuse_setup_or_default(self):
        seen = []

        def operation():
            seen.append("unexpected")

        for app in (hug.commands(callback=operation), hug.CLI(default=operation)):

            @app.cli
            @hug.argument(suggest=["Ada"], on_suggest=operation)
            def invite(name: str):
                seen.append(name)

            result = hug.test.invoke(
                app,
                "--completion",
                "bash",
                "--stdin",
                input="invite\nA\n",
                prog_name="people",
            )
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("separate diagnostic", result.stderr)
        self.assertFalse(seen)

    def test_stem_uses_only_the_explicit_file_word_without_opening_it(self):
        calls = []
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory, "output.v2.txt")
            target.write_bytes(b"original")
            for stream, atomic in (
                (hug.TextOutput, False),
                (hug.TextOutput, True),
                (hug.BinaryOutput, False),
            ):
                with self.subTest(stream=stream, atomic=atomic):

                    @hug.option("output", atomic=atomic)
                    @hug.option("name", suggest_stem="output")
                    def save(*, output: stream, name: str):
                        calls.append(name)

                    result = hug.test.invoke(
                        save,
                        "--completion",
                        "bash",
                        "--stdin",
                        cwd=directory,
                        input=f"--output\n{target}\n--name\nout\n",
                    )
                    self.assertEqual(
                        (result.exit_code, result.stdout, result.stderr),
                        (0, "output.v2\n", ""),
                    )
                    self.assertEqual(target.read_bytes(), b"original")
                    self.assertEqual(list(target.parent.iterdir()), [target])
        self.assertEqual(calls, [])

    def test_stem_aliases_prefix_filtering_and_ambiguous_inputs(self):
        calls = []
        app = hug.commands(callback=lambda: calls.append("setup"))

        @app.cli
        def save(
            *,
            output: Annotated[Path, hug.Option("-o", aliases=("--dest",))],
            name: Annotated[str, hug.Option("-n", suggest_stem="output")],
        ):
            calls.append(name)

        def query(*words):
            result = hug.test.invoke(
                app,
                "--completion",
                "bash",
                "--stdin",
                prog_name="reporter",
                input="\n".join(("save", *words)) + "\n",
            )
            self.assertEqual(result.exit_code, 0, result)
            self.assertEqual(result.stderr, "")
            return result.stdout

        self.assertEqual(query("--dest", "missing/report.csv", "-n", "rep"), "report\n")
        self.assertEqual(query("-oreport.csv", "--name=re"), "--name=report\n")
        self.assertEqual(query("--output=report.csv", "--name", "x"), "")
        for words in (
            (),
            ("-o", ".hidden.txt"),
            ("--dest", "bad;word.txt"),
            ("--output", "one.csv", "-o", "two.csv"),
            ("--output", "-"),
        ):
            with self.subTest(words=words):
                self.assertEqual(query(*words, "--name", ""), "")
        self.assertEqual(calls, [])

    def test_stem_suggestion_does_not_validate_or_supply_a_default(self):
        @hug.option("name", suggest_stem="output")
        def save(*, name: str, output: Path):
            print(name)

        result = hug.test.invoke(save, "--output", "draft.md", "--name", "final")
        self.assertEqual((result.exit_code, result.stdout), (0, "final\n"))
        missing = hug.test.invoke(save, "--output", "draft.md")
        self.assertEqual(missing.exit_code, 2)
        self.assertIn("--name", missing.stderr)
        with self.assertRaises(ValueError):
            hug.Option(suggest_stem="--output")
        with self.assertRaises(ValueError):
            hug.Option(suggest_stem="output", suggest=["example"])

    def test_file_suggestions_keep_text_arguments(self):
        seen = []

        @hug.argument(suggest_files=True)
        def open_item(name: str):
            seen.append(name)

        @hug.argument(path=True)
        def path_item(name: str):
            self.fail("completion dispatched a command")

        for shell in ("bash", "zsh", "fish"):
            with self.subTest(shell=shell):

                def export(command, shell=shell):
                    result = hug.test.invoke(
                        command, "--completion", shell, prog_name="item"
                    )
                    self.assertEqual(result.exit_code, 0, result)
                    self.assertTrue(result.stdout)
                    return result.stdout

                self.assertEqual(export(open_item), export(path_item))
        help_text = hug.test.invoke(open_item, "--help").stdout
        self.assertIn("name <str>", help_text)
        self.assertNotIn("PATH", help_text)
        self.assertFalse(seen)
        self.assertEqual(hug.test.invoke(open_item, "../missing//name").exit_code, 0)
        self.assertEqual(seen, ["../missing//name"])

    def test_file_suggestions_require_public_text(self):
        with self.assertRaises(TypeError):
            hug.Argument(suggest_files=1)
        for option in ({"suggest": ["item"]}, {"path": True}, {"exists": True}):
            with self.assertRaises(ValueError):
                hug.Argument(suggest_files=True, **option)
        for kind, settings in (
            (int, {}),
            (str, {"hidden": True}),
            (str, {"env": "TOKEN"}),
            (Literal["yes", "no"], {}),
        ):
            with self.subTest(kind=kind, settings=settings):

                @hug.argument(suggest_files=True, **settings)
                def command(value: kind):
                    self.fail("invalid declaration ran a command")

                result = hug.test.invoke(
                    command, "--completion", "zsh", prog_name="item"
                )
                self.assertEqual(result.exit_code, 2, result)
                self.assertEqual(result.stdout, "")
                self.assertIn("suggest_files", result.stderr)

    def test_stem_needs_a_public_named_path_and_public_text_target(self):
        for source, target in (
            (str, hug.Option(suggest_stem="output")),
            (Path, hug.Option(suggest_stem="missing")),
            (
                Annotated[Path, hug.Option(hidden=True)],
                hug.Option(suggest_stem="output"),
            ),
            (
                Annotated[Path, hug.Option(aliases=("--token",))],
                hug.Option(suggest_stem="output"),
            ),
            (Path, hug.Option(hidden=True, suggest_stem="output")),
            (Path, hug.Option(aliases=("--password",), suggest_stem="output")),
        ):
            with self.subTest(source=source, target=target):

                def command(*, output: source, name: Annotated[str, target]):
                    self.fail("invalid declaration ran a command")

                result = hug.test.invoke(command, "--completion", "bash")
                self.assertEqual(result.exit_code, 2, result)
                self.assertEqual(result.stdout, "")
                self.assertIn("suggest_stem", result.stderr)

    def test_labels_aliases_and_explicit_duplicates(self):
        seen = []
        app = hug.Group(callback=lambda: seen.append("setup"))

        @app.cli
        def invite(
            name: Annotated[
                list[str] | None,
                hug.Option(
                    "-n",
                    aliases=("--person",),
                    suggest=[("Amy", "First"), ("Ada", "Second")],
                    suggest_once=True,
                ),
            ] = None,
            city: Annotated[str, hug.Option(suggest=["Amy"])] = "",
        ):
            seen.append(name)

        def query(*words, shell="bash"):
            result = hug.test.invoke(
                app,
                "--completion",
                shell,
                "--stdin",
                prog_name="team",
                input="\n".join(("invite", *words)) + "\n",
            )
            self.assertEqual(result.exit_code, 0, result.stderr)
            self.assertEqual(result.stderr, "")
            return result.stdout

        for prefix in (
            ["--name", "Ada"],
            ["--name=Ada"],
            ["--name", "=", "Ada"],
            ["-nAda"],
            ["--person", "Ada"],
        ):
            with self.subTest(prefix=prefix):
                self.assertEqual(query(*prefix, "-n", "A"), "Amy\n")
                self.assertEqual(query(*prefix, "--name="), "--name=Amy\n")
        for shell in ("zsh", "fish", "powershell", "pwsh"):
            self.assertEqual(
                query("-n", "Ada", "--name", "", shell=shell), "Amy\tFirst\n"
            )
        self.assertEqual(query("--city", "Amy", "-n", ""), "Ada\nAmy\n")
        self.assertEqual(query("--name", "Absent"), "")
        self.assertEqual(query("--name", "Ada", "--", "-n", ""), "")
        self.assertEqual(seen, [])
        result = hug.test.invoke(app, "invite", "-n", "Ada", "--name", "Ada")
        self.assertEqual(result.exit_code, 0, result.stderr)
        self.assertEqual(seen, ["setup", ["Ada", "Ada"]])

    def test_public_query_never_runs_a_handler_or_echoes_private_input(self):
        def invite(name: Annotated[str, hug.Option(suggest=["Ada"])] = ""):
            self.fail("query ran the command")

        args = ("--completion", "bash", "--stdin")
        private = "private-test-value"
        with tempfile.TemporaryDirectory() as directory:
            result = hug.test.invoke(
                invite,
                *args,
                input="--name\nA\n",
                cwd=directory,
                env={"PATH": directory},
            )
            self.assertEqual(
                (result.exit_code, result.stdout, result.stderr), (0, "Ada\n", "")
            )
        for command, words in (
            (args, ""),
            (args, private + "\0"),
            (args, "x" * 1_048_576),
            (("--no-input", *args), private),
            (("--completion", "bad", "--stdin"), private),
            ((*args, "unexpected"), private),
        ):
            result = hug.test.invoke(invite, *command, input=words)
            self.assertEqual(result.exit_code, 2, result)
            self.assertEqual(result.stdout, "")
            self.assertNotIn(private, result.stderr)
        disabled = hug.CLI(completion=False)
        disabled.cli(invite)
        self.assertEqual(hug.test.invoke(disabled, *args, input="inv\n").exit_code, 2)

    def test_suggest_once_requires_repeated_public_suggestions(self):
        with self.assertRaises(TypeError):
            hug.Option(suggest_once=1)
        with self.assertRaises(ValueError):
            hug.Option(suggest_once=True)

        def wrong(
            name: Annotated[str, hug.Option(suggest=["Ada"], suggest_once=True)] = "",
        ):
            self.fail("invalid declaration was dispatched")

        result = hug.test.invoke(wrong, "--completion", "bash")
        self.assertEqual(result.exit_code, 2)
        self.assertIn("suggest_once", result.stderr)

    def test_trace_only_declared_selections_of_the_active_option(self):
        app = hug.CLI()

        @app.cli
        def invite(
            name: Annotated[
                list[str] | None,
                hug.Option(
                    "-n",
                    aliases=("--person",),
                    suggest=["Amy", "Ada"],
                    suggest_once=True,
                    trace_suggestions=True,
                ),
            ] = None,
            city: Annotated[str, hug.Option(suggest=["Amy"])] = "",
        ):
            self.fail("completion dispatched a handler")

        def query(*words):
            result = hug.test.invoke(
                app,
                "--completion",
                "bash",
                "--stdin",
                prog_name="team",
                input="invite\n" + "\n".join(words) + "\n",
            )
            self.assertEqual(result.exit_code, 0, result)
            return result

        for prior in (
            ["--name", "Amy"],
            ["--person=Amy"],
            ["-nAmy"],
            ["--name", "=", "Amy"],
        ):
            result = query(*prior, "--name", "A")
            self.assertEqual(result.stdout, "Ada\n")
            self.assertEqual(
                json.loads(result.stderr),
                {"words": ["--name", "Amy", "--name"], "redacted": []},
            )

        private = "private\x1b\u2028"
        result = query(
            "--city", "Ada", "-n", "Amy", "--name", private, "--name=unfinished"
        )
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            json.loads(result.stderr),
            {"words": ["--name", "Amy", "--name", None, "--name"], "redacted": [3]},
        )
        self.assertNotIn("private", result.stderr)
        self.assertNotIn("unfinished", result.stderr)
        for words in (
            ["-n", "Ada", "--city", "A"],
            ["--unknown", "--name", "A"],
            ["--", "--name", ""],
            ["--name", "--", "--name", ""],
            ["-n", "Amy"] * 33 + ["--name", ""],
        ):
            self.assertEqual(query(*words).stderr, "")

    def test_trace_rejects_private_metadata(self):
        with self.assertRaises(TypeError):
            hug.Option(trace_suggestions=1)
        with self.assertRaises(ValueError):
            hug.Option(trace_suggestions=True)
        for settings in (
            {"hidden": True},
            {"names": ("--api-key",)},
            {"env": "SECRET"},
            {"prompt": True},
            {"show_choices": False},
        ):

            @hug.option(suggest=["Ada"], trace_suggestions=True, **settings)
            def invite(name: str):
                self.fail("invalid command ran")

            result = hug.test.invoke(invite, "--completion", "bash")
            self.assertEqual(result.exit_code, 2, result)
            self.assertIn("trace_suggestions", result.stderr)
            self.assertEqual(result.stdout, "")

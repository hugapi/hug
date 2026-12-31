"""Check shell adapters against an installed native executable, without Python on Tab."""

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
        self.group = hug.Group("users")

        @self.group.cli("list", aliases=("ls",))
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
        self.assertEqual(
            proc.stdout.splitlines(),
            ["run", "users", "fast", "data.csv", "data.csv"],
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

    def test_zsh(self):
        # Supply the completion widget's inputs and record the compadd arguments.
        self.check_shell(
            "zsh",
            "zsh",
            ["-f", "-c", 'compdef() { :; }; source "$1"', "test"],
            "zsh",
            r"""
compadd() { shift; print -rl -- "$@"; }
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

        @self.group.cli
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

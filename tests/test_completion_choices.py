"""Exercise the checked-in completion script with Bash's real Tab splitting."""

import os
import shutil
import subprocess
import unittest

import test_static_cli

SOURCE = """from typing import Literal
from pathlib import Path

Path("imported").touch()
Speed = Literal["standard", "express"]

def quote(
    weight: float,
    *,
    shipping_speed: Speed = "standard",
    coverage: Literal["basic", "full"] | None = None,
    pickup: Literal["depot", "home"],
    label: str = "hidden-default",
    token: Literal["hidden-token"] = "hidden-token",
    api_key: Literal["hidden-key"] = "hidden-key",
    key: Literal["redacted"] = "redacted",
    _internal: Literal["private"] = "private",
): ...

def ship(destination: Literal["city", "town"]): ...

def _private(*, delivery: Speed = "standard"): ...
"""


class CompletionChoices(unittest.TestCase):
    cli = test_static_cli.StaticCliTests.cli

    def setUp(self):
        test_static_cli.StaticCliTests.setUp(self)
        self.file.write_text(SOURCE, encoding="utf-8")

    def complete(self, word, target="quote"):
        return self.cli("completion", "--", "run", target, word).stdout.splitlines()

    def test_only_named_public_choices(self):
        self.assertEqual(
            self.complete("--shipping-speed="),
            ["--shipping-speed=express", "--shipping-speed=standard"],
        )
        self.assertEqual(
            self.complete("--shipping-speed=e"), ["--shipping-speed=express"]
        )
        self.assertEqual(self.complete("--coverage=f"), ["--coverage=full"])
        self.assertEqual(self.complete("--pickup=h"), ["--pickup=home"])
        self.assertEqual(self.complete("--destination=", "ship"), [])
        self.assertEqual(self.complete("--delivery=", "file.py:_private"), [])
        for flag in (
            "--internal",
            "--token",
            "--api-key",
            "--key",
            "--label",
            "--null-coverage",
        ):
            self.assertEqual(self.complete(flag + "="), [])
        (self.root / "other.py").write_text(SOURCE, encoding="utf-8")
        self.assertEqual(self.complete("--shipping-speed="), [])

    def test_only_inert_single_words(self):
        self.file.write_text(
            r"""from typing import Literal
def quote(*, speed: Literal["day-1", "day_2", "next.day", "two days", "x=y", "hidden\nline", "a;b", "$(echo bad)", "*"]): ...
""",
            encoding="utf-8",
        )
        self.assertEqual(
            self.complete("--speed="),
            ["--speed=day-1", "--speed=day_2", "--speed=next.day"],
        )

    def bash_run(self, *words):
        script = self.cli("completion", "bash").stdout
        result = subprocess.run(
            [
                shutil.which("bash"),
                "--noprofile",
                "--norc",
                "-c",
                script
                + r"""
COMP_WORDS=(hug run "$@")
COMP_CWORD=$(($# + 1))
_hug_complete
for reply in "${COMPREPLY[@]}"; do printf '%s\n' "$reply"; done
""",
                "bash",
                *words,
            ],
            cwd=self.root,
            env={"PATH": str(self.binary.parent), "HUG_PYTHON": "missing-python"},
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        self.assertFalse((self.root / "imported").exists())
        self.assertEqual(result.stderr, "")
        return result.stdout.splitlines()

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
    def test_mounted_commands_and_flags_complete_without_imports(self):
        self.file.write_text(
            """from pathlib import Path
Path("imported").touch()
import hug

app = hug.CLI()
staff = hug.CLI("staff", hidden=True)

@app.cli
@hug.option("internal", hidden=True)
def hello(name: str = "World", internal: str = "private"):
    raise AssertionError

@app.cli
def bye(): ...

@app.cli(hidden=True)
def hidden(code: str = "private"): ...

@staff.cli
def reset(code: str = "private"): ...

app.include(staff)
hug.mount(app)
""",
            encoding="utf-8",
        )
        self.assertCountEqual(self.bash_run("file.py", ""), ["hello", "bye"])
        self.assertEqual(self.bash_run("file.py", "he"), ["hello"])
        flags = self.bash_run("file.py", "hello", "--")
        self.assertIn("--name", flags)
        self.assertNotIn("--internal", flags)
        self.assertNotIn("--code", self.bash_run("file.py", "hidden", "--"))
        self.assertNotIn("--code", self.bash_run("file.py", "staff", "reset", "--"))
        self.file.write_text("", encoding="utf-8")
        self.assertEqual(self.bash_run("file.py", ""), [])

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
    def test_plain_file_selector_with_and_without_colon_word_break(self):
        self.file.write_text(
            """from pathlib import Path
Path("imported").touch()
def hello(name: str = "World"): ...
def _private(code: str = "private"): ...
""",
            encoding="utf-8",
        )
        for selector in (("file.py:hello",), ("file.py", ":", "hello")):
            with self.subTest(selector=selector):
                self.assertIn("--name", self.bash_run(*selector, "--"))
        self.assertNotIn("--code", self.bash_run("file.py", ":", "_private", "--"))

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
    def test_value_prefix_stays_in_shell(self):
        bash = shutil.which("bash")
        logger = self.root / "hug"
        logger.write_text(
            f"#!{bash}\nprintf '%s\\n' \"$@\" >> arguments\n", encoding="utf-8"
        )
        logger.chmod(0o700)
        script = self.cli("completion", "bash").stdout
        subprocess.run(
            [
                bash,
                "--noprofile",
                "--norc",
                "-c",
                script
                + """
COMP_WORDS=(hug run quote --token = dummy)
COMP_CWORD=5
_hug_complete
COMP_WORDS=(hug run quote --token=dummy)
COMP_CWORD=3
_hug_complete
COMP_WORDS=(hug run quote --token=dummy "")
COMP_CWORD=4
_hug_complete
COMP_WORDS=(hug run quote --token dummy)
COMP_CWORD=4
_hug_complete
echo FILE_CASES >> arguments
COMP_WORDS=(hug run file.py hello --token privatevalue --)
COMP_CWORD=6
_hug_complete
COMP_WORDS=(hug run file.py hello --token=privatevalue)
COMP_CWORD=4
_hug_complete
COMP_WORDS=(hug run file.py : hello --token privatevalue --)
COMP_CWORD=7
_hug_complete
""",
            ],
            cwd=self.root,
            env={"PATH": str(self.root)},
            check=True,
            timeout=10,
        )
        plain, files = (self.root / "arguments").read_text().split("FILE_CASES\n")
        self.assertEqual(
            plain.splitlines(), ["completion", "--", "run", "quote", "--token="] * 3
        )
        # Neither a mounted command nor a split selector should send option
        # values in launcher arguments while recovering the command path.
        self.assertNotIn("privatevalue", files)

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
    def test_unsplit_assignment_respects_readline_boundary(self):
        script = self.cli("completion", "bash").stdout
        result = subprocess.run(
            [
                shutil.which("bash"),
                "--noprofile",
                "--norc",
                "-c",
                script
                + """
COMP_WORDS=(hug run quote --shipping-speed=e)
COMP_CWORD=3
for COMP_WORDBREAKS in '=' ':'; do
    _hug_complete
    echo "${COMPREPLY[@]}"
done
""",
            ],
            cwd=self.root,
            env={"PATH": str(self.binary.parent), "HUG_PYTHON": "missing-python"},
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        self.assertEqual(
            result.stdout.splitlines(), ["express", "--shipping-speed=express"]
        )

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
    def test_tab_in_interactive_bash(self):
        # The function captures the line Readline would run. Inside completion,
        # 'command hug' still calls the installed executable with Python absent.
        script = self.cli("completion", "bash").stdout
        lines = r"""
hug() { printf '%s\n' "$*"; }
hug run quote 10 --shipping-speed=e<TAB>
hug run quote 10 --shipping-speed s<TAB>
hug run quote 10 --coverage=f<TAB>
COMP_WORDBREAKS="${COMP_WORDBREAKS//=/}"
hug run quote 10 --shipping-speed=e<TAB>
hug run quote 10 --pickup=d<TAB>
exit
"""
        result = subprocess.run(
            [shutil.which("bash"), "--noprofile", "--norc", "-i"],
            input=script + "\n" + lines.replace("<TAB>", "\t"),
            cwd=self.root,
            env={
                "PATH": str(self.binary.parent),
                "HUG_PYTHON": "missing-python",
                "HOME": str(self.root),
                "HISTFILE": os.devnull,
                "INPUTRC": os.devnull,
                "TERM": "dumb",
            },
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(
            result.stdout.splitlines(),
            [
                "run quote 10 --shipping-speed=express",
                "run quote 10 --shipping-speed standard",
                "run quote 10 --coverage=full",
                "run quote 10 --shipping-speed=express",
                "run quote 10 --pickup=depot",
            ],
        )
        self.assertFalse((self.root / "imported").exists())

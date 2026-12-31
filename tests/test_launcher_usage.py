"""Usage for plain functions and mounted groups through the installed launcher."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG


class LauncherUsage(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "example.py").write_text(
            """
from pathlib import Path

def main(name: str, password: str = "private-default"):
    Path("called").touch()
    return name

def pair(first: str, second: int, *, full_name: str):
    Path("called").touch()
    return first
""",
            encoding="utf-8",
        )

    def launch(self, name, *args, status=2):
        result = subprocess.run(
            [HUG, "run", f"example.py:{name}", *args],
            cwd=self.root,
            check=False,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertEqual((self.root / "called").exists(), status == 0)
        return result

    def test_empty_file_help_does_not_import_or_enable_execution(self):
        source = self.root / "empty.py"
        for text, complete in (
            ("", True),
            ("from missing_module import thing\ndef _private(): pass\n", True),
            (
                'from pathlib import Path\nPath("called").touch()\ndef _private(): pass\n',
                False,
            ),
        ):
            source.write_text(text, encoding="utf-8")
            for args in (["-h"], ["--help"], [], ["missing"], ["--help", "other"]):
                with self.subTest(text=text, args=args):
                    result = subprocess.run(
                        [HUG, "run", source.name, *args],
                        cwd=self.root,
                        env=dict(os.environ, HUG_PYTHON=sys.executable),
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                    )
                    self.assertFalse((self.root / "called").exists())
                    self.assertNotIn("_private", result.stdout + result.stderr)
                    if complete and args in (["-h"], ["--help"]):
                        self.assertEqual(result.returncode, 0, result)
                        self.assertEqual(result.stderr, "")
                        self.assertIn("No public commands found", result.stdout)
                        self.assertIn("hug inspect", result.stdout)
                    else:
                        self.assertEqual(result.returncode, 2, result)
                        self.assertEqual(result.stdout, "")

    def test_file_help_lists_public_summaries_without_running_commands(self):
        source = self.root / "catalog.py"
        source.write_text(
            r'''
import hug

@hug.cli()
def hello():
    """Say hi\fPrivate notes."""
    open("called", "w").close()

@hug.cli(short_help="Short", help="Long help")
def bye():
    """Private documentation."""
    open("called", "w").close()

@hug.cli(hidden=True)
def secret():
    """Private command."""
    open("called", "w").close()
''',
            encoding="utf-8",
        )
        for args in (["--help"], ["-h"], []):
            result = subprocess.run(
                [HUG, "run", source.name, *args],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result)
            self.assertFalse(result.stderr)
            rows = ["  hello  Say hi", "  bye  Short"] if args else ["  hello", "  bye"]
            self.assertEqual(result.stdout.splitlines(), ["Commands:", *rows])
            self.assertFalse((self.root / "called").exists())

    def test_private_only_docstring_never_becomes_help(self):
        source = self.root / "notes.py"
        source.write_text(
            'import hug\n@hug.cli()\ndef notes():\n    """\\fPrivate notes."""\n',
            encoding="utf-8",
        )
        for args in (["--help"], ["notes", "--help"]):
            result = subprocess.run(
                [HUG, "run", source.name, *args],
                cwd=self.root,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result)
            self.assertIn("notes", result.stdout)
            self.assertNotIn("Private", result.stdout)
            self.assertFalse(result.stderr)

    def test_publish_file_functions_as_a_named_cli(self):
        source = self.root / "hello.py"
        source.write_text(
            """
import hug
from pathlib import Path

def helper():
    raise AssertionError("not a command")

def greet(name: str = "World"):
    'Say hello'
    Path("called").write_text(name)
    print("Hello", name)

def bye():
    return "Goodbye"

application = hug.CLI.publish(greet, bye)
""",
            encoding="utf-8",
        )
        for args, status, text in (
            (["--help"], 0, "greet  Say hello"),
            (["greet", "--help"], 0, "--name"),
            (["helper"], 2, ""),
            (["greet", "--name"], 2, ""),
            (["bye"], 0, "Goodbye"),
            (["greet", "--name", "Camila"], 0, "Hello Camila"),
        ):
            result = subprocess.run(
                [HUG, "run", source.name, *args],
                check=False,
                cwd=self.root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, status, result)
            if status:
                self.assertTrue(result.stderr)
                self.assertFalse(result.stdout)
            else:
                self.assertIn(text, result.stdout)
                self.assertFalse(result.stderr)
            self.assertNotIn("helper", result.stdout)
            marker = self.root / "called"
            if text == "Hello Camila":
                self.assertEqual(marker.read_text(), "Camila")
                self.assertEqual(result.stdout, "Hello Camila\n")
            else:
                self.assertFalse(marker.exists())

    def test_publish_only_plain_local_functions_and_seal_the_group(self):
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                """
import hug
from hug._registry import bindings
import sys

def helper(): pass
def greet(name: str = "World"):
    return "Hello " + name

guarded = hug.CLI(requires=lambda: False)
@guarded.cli
def protected():
    raise AssertionError("denied")

for functions in ((greet, protected), (greet, greet), (greet, print), (lambda: None,)):
    try:
        hug.CLI.publish(*functions)
    except (TypeError, ValueError):
        pass
    else:
        raise AssertionError("invalid publication accepted")
    assert not bindings(sys.modules[__name__])

application = hug.CLI.publish(greet)
assert application.commands == {"greet": greet}
assert greet() == "Hello World"
assert hug.test.invoke(application, "greet").stdout == "Hello World\\n"
try:
    application.cli(helper)
except ValueError:
    pass
else:
    raise AssertionError("changed a mounted application")
""",
            ],
            check=False,
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result)

    def test_select_public_mounted_group(self):
        source = self.root / "team.py"
        source.write_text(
            """
import hug

def record(event):
    with open("called", "a") as events:
        print(event, file=events)

app = hug.CLI(callback=lambda: record("root"))
members = hug.CLI("users", callback=lambda: record("users"))
groups = hug.CLI("teams")
admin = hug.CLI("admin", hidden=True)
private = hug.CLI("_private")

@members.cli("show")
def show():
    record("show")

@groups.cli("list")
@admin.cli("list")
@private.cli("list")
@app.cli("status", aliases=("health",))
def status():
    record("other")

members.include(groups)
app.include(members)
app.include(admin)
app.include(private)
hug.mount(app)
""",
            encoding="utf-8",
        )

        def select(*args):
            return subprocess.run(
                [HUG, "run", source.name, "--group", *args],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )

        events = self.root / "called"
        help_result = select("users", "--help")
        self.assertEqual(help_result.returncode, 0, help_result)
        self.assertEqual(help_result.stderr, "")
        self.assertIn("show", help_result.stdout)
        self.assertNotIn("status", help_result.stdout)
        self.assertFalse(events.exists())
        for args in (
            (),
            ("",),
            ("--help",),
            ("health",),
            ("status",),
            ("_private", "list"),
            ("admin", "list"),
            ("users.teams", "list"),
            ("teams", "list"),
            ("members", "show"),
            ("missing",),
        ):
            with self.subTest(args=args):
                result = select(*args)
                self.assertEqual(result.returncode, 2, result)
                self.assertEqual(result.stdout, "")
                self.assertIn("No matching group", result.stderr)
                self.assertFalse(events.exists())
        result = select("users", "show")
        self.assertEqual(result.returncode, 0, result)
        self.assertEqual(events.read_text().splitlines(), ["root", "users", "show"])

    def test_disabled_command_help_in_script_and_file_launcher(self):
        source = self.root / "tool.py"
        source.write_text(
            """import hug

@hug.cli(help_option=False)
def main():
    return "done"

if __name__ == "__main__":
    hug.run(main)
""",
            encoding="utf-8",
        )
        for prefix in (
            [sys.executable, "-I", source.name],
            [HUG, "run", source.name, "main"],
        ):
            for word in ("--help", "-h"):
                result = subprocess.run(
                    [*prefix, word],
                    check=False,
                    cwd=self.root,
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.assertEqual((result.returncode, result.stdout), (2, ""), result)
                self.assertIn("Unknown option", result.stderr)
                self.assertNotIn("Try", result.stderr)

    def test_plain_print_and_return_are_distinct(self):
        (self.root / "greeting.py").write_text(
            """def main(name: str):
    print("Hello", name)

def literal():
    return "null"

def empty():
    return ""
"""
        )
        for separator in (" ", ":"):

            def launch(name, *words, separator=separator):
                target = ("greeting.py" + separator + name).split()
                return subprocess.run(
                    [HUG, "run", *target, *words],
                    check=False,
                    cwd=self.root,
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    capture_output=True,
                    text=True,
                    timeout=10,
                )

            for name, words, output in (
                (
                    "main",
                    ["Ada"],
                    "Hello Ada\n" if separator == " " else "Hello Ada\nnull\n",
                ),
                ("literal", [], "null\n"),
                ("empty", [], "\n"),
            ):
                result = launch(name, *words)
                self.assertEqual(
                    (result.returncode, result.stdout, result.stderr),
                    (0, output, ""),
                    result,
                )
            usage = f"Usage: hug run [FILE.py]{separator}main [OPTIONS] {{name}}"
            result = launch("main", "--help")
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            self.assertIn(usage, result.stdout)
            self.assertIn("--help", result.stdout)
            result = launch("main")
            self.assertEqual((result.returncode, result.stdout), (2, ""))
            self.assertIn(usage, result.stderr)
            self.assertIn("--help", result.stderr)

    def test_standalone_missing_positional_recovery(self):
        (self.root / "pair.py").write_text(
            """import hug

def pair(first: str, second: str):
    raise AssertionError("unexpected call")

hug.run(pair)
"""
        )
        result = subprocess.run(
            [sys.executable, "-I", "pair.py", "private-value"],
            check=False,
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("Usage: pair.py [OPTIONS] {first} {second}", result.stderr)
        self.assertIn("Try 'pair.py --help'", result.stderr)
        self.assertNotIn("private-value", result.stderr)

    def test_missing_argument(self):
        result = self.launch("main")
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            result.stderr.splitlines(),
            [
                "Usage: hug run [FILE.py]:main [OPTIONS] {name}",
                "Try 'hug run [FILE.py]:main --help' for help.",
                "main: name / required · name is required.",
            ],
        )

    def test_partial_input(self):
        result = self.launch("pair", "private-value")
        self.assertEqual(
            result.stderr.splitlines()[0],
            "Usage: hug run [FILE.py]:pair [OPTIONS] {first} {second}",
        )
        self.assertIn("full_name / required", result.stderr)
        self.assertNotIn("private-value", result.stderr)

    def test_invalid_value(self):
        result = self.launch("pair", "one", "two", "--full-name", "Ada")
        self.assertIn("Invalid value", result.stderr)
        self.assertNotIn("Usage:", result.stderr)

    def test_valid_input(self):
        result = self.launch("main", "Ada", status=0)
        self.assertEqual(result.stdout, "Ada\n")
        self.assertEqual(result.stderr, "")

    def test_module_launcher_uses_its_own_environment(self):
        other = self.root / "hug"
        other.write_text("#!/bin/sh\ntouch ran\n")
        other.chmod(0o700)
        script = self.root / "commands.py"
        script.write_text(
            'import hug\nfrom pathlib import Path\nPath("ran").touch()\n'
            "app = hug.CLI()\n@app.cli\ndef hello(): pass\n"
        )
        for args in (
            ["--version"],
            ["docs", script.name, "--commands"],
            ["invalid-command"],
        ):

            def invoke(*prefix, args=args):
                result = subprocess.run(
                    [*prefix, *args],
                    cwd=self.root,
                    check=False,
                    capture_output=True,
                    env=dict(
                        os.environ,
                        PATH=str(self.root) + os.pathsep + os.environ["PATH"],
                    ),
                    timeout=15,
                )
                return result.returncode, result.stdout, result.stderr

            expected = invoke(HUG)
            self.assertEqual(invoke(sys.executable, "-I", "-m", "hug"), expected)
            self.assertEqual(expected[0], 1 if "invalid-command" in args else 0)
            self.assertFalse((self.root / "ran").exists())

    @unittest.skipUnless(os.name == "posix", "POSIX completion installation")
    def test_launcher_installs_only_the_exported_adapter(self):
        env = dict(
            os.environ,
            HOME=str(self.root),
            XDG_CONFIG_HOME="",
            XDG_DATA_HOME="",
            BASH_COMPLETION_USER_DIR="",
            SHELL="/not/executed/bash",
        )

        def invoke(*args):
            return subprocess.run(
                [HUG, *args],
                cwd=self.root,
                env=env,
                check=False,
                text=True,
                capture_output=True,
                timeout=10,
            )

        before = set(self.root.rglob("*"))
        for args in (["bash", "--stdin"], ["../private"]):
            denied = invoke("--install-completion", *args)
            self.assertEqual((denied.returncode, denied.stdout), (2, ""))
            self.assertEqual(set(self.root.rglob("*")), before)
        for shell, name in (
            ("bash", ".local/share/bash-completion/completions/hug"),
            ("fish", ".config/fish/completions/hug.fish"),
            ("zsh", ".zfunc/_hug-hug"),
            ("powershell", ".config/powershell/completions/hug.ps1"),
        ):
            target = self.root / name
            script = invoke("completion", shell)
            self.assertEqual(script.returncode, 0, script)
            self.assertFalse(target.exists())
            args = [] if shell == "bash" else [shell]
            result = invoke("--install-completion", *args)
            self.assertEqual((result.returncode, result.stderr), (0, ""), result)
            self.assertIn(str(target), result.stdout)
            self.assertIn(script.stdout, target.read_text())
            target.write_text("keep")
            self.assertEqual(invoke("--install-completion", *args).returncode, 2)
            self.assertEqual(target.read_text(), "keep")

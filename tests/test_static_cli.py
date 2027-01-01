"""Check the installed CLI with no usable project interpreter."""

import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

SHIPPING = '''from pathlib import Path
Path("imported").touch()
import imaginary_dependency


def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)
'''


class StaticCliTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory(prefix="hug static ")
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        scripts = Path(sysconfig.get_path("scripts"))
        default = scripts / ("hug.exe" if os.name == "nt" else "hug")
        self.binary = Path(os.environ.get("HUG_BIN", default)).resolve()
        self.file = self.root / "file.py"
        self.file.write_text(SHIPPING, encoding="utf-8")

    def cli(self, *args, status=0):
        empty = str(self.root)
        env = dict(
            os.environ,
            PATH=empty,
            PYTHONHOME=empty,
            VIRTUAL_ENV=empty,
            HUG_PYTHON=str(self.root / "missing-python"),
        )
        result = subprocess.run(
            [self.binary, *args],
            cwd=self.root,
            check=False,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertFalse((self.root / "imported").exists())
        if status:
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr)
        return result

    def test_command_markdown_is_static_and_redacted(self):
        self.file.write_text(
            SHIPPING
            + '''
import hug
app = hug.CLI(cli_help="Demo", epilog="The end")
admin = hug.CLI("admin")

@admin.cli
@hug.option("internal", hidden=True)
def create(name: str, internal: str = "private", key: str = "secret"):
    """Create a user <script>alert(1)</script>."""
    raise AssertionError

app.include(admin)
''',
            encoding="utf-8",
        )
        args = ("docs", "file.py", "--commands", "--name", "tool", "--title", "My CLI")
        body = self.cli(*args).stdout
        for text in (
            "# My CLI",
            "Demo",
            "The end",
            "tool admin create",
            "Create a user",
            "--key",
        ):
            self.assertIn(text, body)
        for text in ("<script>", "secret", "internal", "private", "calculate_shipping"):
            self.assertNotIn(text, body)
        path = self.root / "commands.md"
        saved = self.cli(*args, "--output", path.name)
        self.assertIn("Docs saved", saved.stdout)
        self.assertEqual(path.read_text(encoding="utf-8"), body)
        path.write_text("keep", encoding="utf-8")
        self.cli(*args, "--output", path.name, status=2)
        self.assertEqual(path.read_text(encoding="utf-8"), "keep")
        if os.name != "nt":
            link = self.root / "link.md"
            link.symlink_to("missing.md")
            self.cli(*args, "--output", link.name, status=2)
            self.assertFalse((self.root / "missing.md").exists())

    def test_command_markdown_refuses_ambiguous_or_invalid_exports(self):
        cmd = ("docs", "file.py", "--commands", "--output", "guide.md")
        self.cli(*cmd, status=2)
        self.file.write_text(
            "import hug\napp = hug.CLI()\n@app.cli\ndef greet(): pass\n",
            encoding="utf-8",
        )
        for args in (
            ("--name", "unsafe;command"),
            ("--title", "bad\nheading"),
            ("--output", "other.md"),
            ("--title", "--name"),
            ("--extra",),
        ):
            self.cli(*cmd, *args, status=2)
        self.cli(*cmd[:-1], "script.py", status=2)
        self.file.write_text(
            'import hug\napp = hug.CLI()\n@app.cli("hi;whoami")\ndef greet(): pass\n',
            encoding="utf-8",
        )
        self.cli(*cmd, status=2)
        self.assertEqual(list(self.root.glob("*.md")), [])
        self.assertFalse((self.root / "script.py").exists())

    def test_initial_commands_keep_text_and_suggestions_without_import(self):
        self.file.write_text(
            """from pathlib import Path
import hug
Path("imported").touch()

@hug.argument("username", suggest_files=True)
def delete(username: str):
    raise AssertionError

app = hug.CLI(commands=[delete, lambda: None])
""",
            encoding="utf-8",
        )
        result = self.cli("inspect", "file.py", "--commands", "--json")
        (command,) = json.loads(result.stdout)["commands"]
        self.assertEqual(command["name"], "delete")
        (username,) = command["parameters"]
        self.assertEqual(username["type"], "str")
        self.assertTrue(username["suggest_files"])
        self.assertFalse(username.get("path"))

    def test_script_group_bare_decorators_are_static(self):
        self.file.write_text(
            SHIPPING
            + """
from typing import Annotated
import hug
app = hug.CLI()

@app.cli
def create(name: Annotated[str, hug.Argument(check=missing_check, suggest=("A", ("image:dev", "Local build")))], verbose: Annotated[int, hug.Option("-v", count=True)] = 0):
    raise AssertionError

@app.cli("remove")
def delete(force: Annotated[bool, hug.Option("-f", negative="-F")] = False):
    raise AssertionError

if __name__ == "__main__":
    app()
""",
            encoding="utf-8",
        )
        result = self.cli("inspect", "file.py", "--commands", "--json")
        rows = json.loads(result.stdout)["commands"]
        self.assertEqual([row["name"] for row in rows], ["create", "remove"])
        self.assertTrue(rows[0]["parameters"][0]["check"])
        self.assertEqual(
            rows[0]["parameters"][0]["suggest"], ["A", ["image:dev", "Local build"]]
        )
        self.assertTrue(rows[0]["parameters"][1]["count"])
        force = rows[1]["parameters"][0]
        self.assertEqual(force["negative"], "--no-force")
        self.assertEqual(force["negative_short"], "-F")

    def test_repeat_suggestions_are_static(self):
        source = (
            SHIPPING
            + """
from typing import Annotated
import hug
app = hug.CLI()

@app.cli
def invite(name: Annotated[list[str] | None, hug.Option("-n", suggest=["Amy","Ada"], suggest_once=True, trace_suggestions=True)] = None):
    raise AssertionError
"""
        )
        self.file.write_text(source)
        result = self.cli("inspect", "file.py", "--commands", "--json")
        field = json.loads(result.stdout)["commands"][0]["parameters"][0]
        self.assertTrue(field["suggest_once"])
        self.assertTrue(field["trace_suggestions"])
        self.assertEqual(field["suggest"], ["Amy", "Ada"])
        self.file.write_text(source.replace("list[str]", "str"))
        self.assertIn(
            "suggest_once",
            self.cli("inspect", "file.py", "--commands", "--json", status=2).stderr,
        )

    def test_prompt_decorators_are_static_options(self):
        source = """
from pathlib import Path
import hug
from hug import prompts
Path("imported").touch()
app = hug.CLI()

@app.cli
@prompts(city="City", confirmation="Receipt")
@hug.prompts("password", "Password", hide_input=True, confirmation=True)
def join(city: str, confirmation: str, password: str = "private"):
    raise AssertionError
"""
        self.file.write_text(source)
        result = self.cli("inspect", "file.py", "--commands", "--json")
        self.assertNotIn("private", result.stdout)
        fields = json.loads(result.stdout)["commands"][0]["parameters"]
        self.assertEqual(
            [(f["flag"], f["prompt"]) for f in fields],
            [
                ("--city", "City"),
                ("--confirmation", "Receipt"),
                ("--password", "Password"),
            ],
        )
        self.assertTrue(fields[-1]["hide_input"])
        self.assertTrue(fields[-1]["confirmation"])
        for change in (
            'password="Password"',
            '"password", "Password"',
            '"password", "Password", hide_input=1',
            '"password", "Password", hide_input=True, extra=True',
            'other="Unknown"',
            'city="Duplicate"',
            "label=make_label()",
            "**labels",
            "",
        ):
            with self.subTest(change=change):
                declaration = source.split("@hug.prompts(")[1].split(")")[0]
                self.file.write_text(source.replace(declaration, change))
                self.cli("inspect", "file.py", "--commands", "--json", status=2)

    def test_exact_positive_forms_are_static(self):
        self.file.write_text("""
from pathlib import Path
from typing import Annotated
import hug
Path("imported").touch()
app = hug.CLI()

@app.cli
def lookup(user_name: Annotated[str, hug.Option(names=["-n", "--name"])],
           limit: Annotated[int, hug.Option(names=("-l",))]):
    raise AssertionError
""")
        result = self.cli("inspect", "file.py", "--commands", "--json")
        user, limit = json.loads(result.stdout)["commands"][0]["parameters"]
        self.assertEqual((user["flag"], user["aliases"]), ("--name", ["-n"]))
        self.assertEqual(limit["flag"], "-l")
        self.assertNotIn("--user-name", result.stdout)
        self.assertNotIn("--limit", result.stdout)

    def test_exact_negative_forms_are_static(self):
        self.file.write_text("""
from pathlib import Path
from typing import Annotated
import hug
Path("imported").touch()
app = hug.CLI()

@app.cli
def deploy(force: Annotated[bool, hug.Option(negative=False)]=False,
           prod: Annotated[bool, hug.Option(negative=("--demo", "-d"))]=True):
    raise AssertionError
""")
        result = self.cli("inspect", "file.py", "--commands", "--json")
        force, prod = json.loads(result.stdout)["commands"][0]["parameters"]
        self.assertNotIn("negative", force)
        self.assertEqual((prod["negative"], prod["negative_short"]), ("--demo", "-d"))

    def test_help_settings_are_inspected_without_imports(self):
        self.file.write_text(
            SHIPPING
            + """
from typing import Annotated
import hug
app = hug.CLI()

@app.cli
def search(name: Annotated[str, hug.Argument(panel="People", metavar="USER", env="WHO", show_env=False)],
           area: Annotated[str, hug.Option("-s", aliases=["-x"], panel="Location", default_label="working area")] = "internal",
           old: Annotated[bool, hug.Option(hidden=True)] = False,
           rank: Annotated[int, hug.Option(clamp=(-1, None))] = 0):
    raise AssertionError
""",
            encoding="utf-8",
        )
        result = self.cli("inspect", "file.py", "--commands", "--json")
        name, area, old, rank = json.loads(result.stdout)["commands"][0]["parameters"]
        self.assertEqual(name["panel"], "People")
        self.assertEqual(area["panel"], "Location")
        self.assertEqual(name["metavar"], "USER")
        self.assertFalse(name["show_env"])
        self.assertEqual(area["aliases"], ["-x"])
        self.assertEqual(area["default_label"], "working area")
        self.assertTrue(old["hidden"])
        self.assertEqual(rank["clamp"], [-1, None])

    def test_hook_metadata_without_executing_user_functions(self):
        self.file.write_text(
            SHIPPING
            + """
from typing import Annotated
import hug
app = hug.CLI()

@app.cli
def search(name: Annotated[str, hug.Argument(default_factory=unresolved)],
           count: Annotated[int, hug.Option(parser=another_missing_name)]):
    raise AssertionError
""",
            encoding="utf-8",
        )
        result = self.cli("inspect", "file.py", "--commands", "--json")
        name, count = json.loads(result.stdout)["commands"][0]["parameters"]
        self.assertTrue(name["default_factory"])
        self.assertTrue(count["parser"])

    def test_file_stream_metadata_does_not_open_files(self):
        self.file.write_text(
            SHIPPING
            + """
import hug
from hug import BinaryInput, TextAppend
from typing import Annotated
app = hug.CLI()

@app.cli
def copy(source: BinaryInput, *, dest: Annotated[hug.BinaryOutput, hug.Option("-d")]):
    raise AssertionError

@app.cli
def log(source: hug.TextInput, *, out: hug.TextOutput, audit: TextAppend):
    raise AssertionError
""",
            encoding="utf-8",
        )
        rows = json.loads(
            self.cli("inspect", "file.py", "--commands", "--json").stdout
        )["commands"]
        fields = [field for row in rows for field in row["parameters"]]
        self.assertEqual([p["file_mode"] for p in fields], ["rb", "wb", "r", "w", "a"])
        self.assertTrue(fields[0]["positional"])
        self.assertEqual(fields[1]["short"], "-d")
        self.assertEqual(fields[3]["flag"], "--out")
        self.file.write_text(self.file.read_text() + "\nBinaryInput = str\n")
        self.cli("inspect", "file.py", "--commands", "--json", status=2)

    def test_atomic_file_metadata(self):
        source = (
            SHIPPING
            + """
import hug
from typing import Annotated
app = hug.CLI()

@app.cli
def save(out: Annotated[hug.BinaryOutput, hug.Option(atomic=True)]):
    raise AssertionError
"""
        )
        self.file.write_text(source)
        result = self.cli("inspect", "file.py", "--commands", "--json")
        (field,) = json.loads(result.stdout)["commands"][0]["parameters"]
        self.assertTrue(field["atomic"])
        self.assertEqual(field["file_mode"], "wb")
        for kind in ("TextInput", "TextAppend", "TextExclusive"):
            self.file.write_text(source.replace("BinaryOutput", kind))
            self.cli("inspect", "file.py", "--commands", "--json", status=2)

    def test_stream_checks_require_atomic_output_without_resolving_callbacks(self):
        source = (
            SHIPPING
            + """
import hug
from typing import Annotated
app = hug.CLI()

@app.cli
@hug.argument("out", check=missing_check, atomic=True)
def save(out: hug.TextOutput, *, other: Annotated[hug.BinaryOutput, hug.Option(atomic=True, check=missing_check)]):
    raise AssertionError
"""
        )
        self.file.write_text(source)
        result = self.cli("inspect", "file.py", "--commands", "--json")
        fields = json.loads(result.stdout)["commands"][0]["parameters"]
        self.assertEqual([field["file_mode"] for field in fields], ["w", "wb"])
        for field in fields:
            self.assertIs(field["atomic"], True)
            self.assertIs(field["check"], True)
        self.assertNotIn("missing_check", result.stdout)
        for invalid in (
            source.replace(", atomic=True", ""),
            source.replace("atomic=True,", "atomic=False,"),
            source.replace("TextOutput", "TextInput"),
            source.replace("BinaryOutput", "BinaryInput"),
            source.replace("TextOutput", "TextAppend"),
            source.replace("TextOutput", "TextExclusive"),
            source.replace("check=missing_check", "parser=missing_check"),
        ):
            with self.subTest(invalid=invalid):
                self.file.write_text(invalid)
                self.cli("inspect", "file.py", "--commands", "--json", status=2)

    def test_live_commands_are_not_discarded_decorators(self):
        package = self.root / "pkg"
        package.mkdir()
        (package / "__init__.py").touch()
        (package / "ops.py").write_text("def run(): return True")
        for definition, registration, command in (
            ("def run(x: str | None=None): pass", "app.cli(run)", "run"),
            ("def run(x: list[str]): pass", "app.cli(run)", "run"),
            (
                "from typing import Literal\ndef run(x: Literal['a','b']): pass",
                "app.cli(run)",
                "run",
            ),
            ("def run(x): pass", "app.cli(run)", "run"),
            (
                "def actor(request): pass\n@hug.cli(provide={'_a':actor})\ndef run(_a=None): pass",
                "app.cli(run)",
                "run",
            ),
            ("from textwrap import dedent", "app.cli(dedent)", "dedent"),
            ("other=hug.Group()\ndef run(): pass", "app.cli(run)", "run"),
            ("@hug.cli()\ndef run(): pass", "app.include(run,name='sub')", "sub run"),
            ("from pkg.ops import run", "app.cli(run)", "run"),
        ):
            with self.subTest(definition=definition):
                code = f"import hug\napp=hug.Group()\n{definition}\n{registration}\n"
                entry = package / "entry.py"
                entry.write_text(code)
                check = self.cli("check", "pkg/entry.py")
                self.assertNotIn("HUG-BINDING-001", check.stdout + check.stderr)
                if "pkg.ops" in definition:
                    self.assertIn(
                        "run",
                        self.cli(
                            "inspect", "pkg/entry.py", "--commands", "--json"
                        ).stdout,
                    )
                    self.assertNotIn("HUG-GROUP-001", check.stdout + check.stderr)
                live = subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-c",
                        "import sys; sys.path.insert(0,'.'); from pkg.entry import app; raise SystemExit(app.main(sys.argv[1:]))",
                        *command.split(),
                        "--help",
                    ],
                    check=False,
                    cwd=self.root,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(live.returncode, 0, live)
                self.assertIn("usage:", live.stdout.lower())

    def test_signed_command_defaults(self):
        self.file.write_text("""import hug
from typing import Annotated
app=hug.Group()
@app.cli()
def move(offset:Annotated[int,hug.Option(default=-5)]=1, rate:float=-1.25):
    return [offset,rate]
if __name__ == "__main__":
    raise SystemExit(app.main())
""")
        self.cli("check", "file.py")
        fields = json.loads(
            self.cli("inspect", "file.py", "--commands", "--json").stdout
        )["commands"][0]["parameters"]
        self.assertEqual([field["default"] for field in fields], [-5, -1.25])
        command = [sys.executable, "-I", str(self.file), "move"]
        help_text = subprocess.check_output([*command, "--help"], text=True)
        for value in ("-5", "-1.25"):
            self.assertIn(value, help_text)
        self.assertEqual(json.loads(subprocess.check_output(command)), [-5, -1.25])

    def test_same_contract_for_static_and_live_registrations(self):
        from types import ModuleType

        import hug

        code = """import hug
from typing import Annotated
Quiet = Annotated[bool, hug.Option(default=False)]
@hug.cli("ready", result="status")
def check(quiet: Quiet=True) -> bool:
    return quiet
app = hug.Group(cli_result="silent")
app.cli(check)
app.cli("query", output="json", defaults={"quiet": True})(check)
"""
        self.file.write_text(code, encoding="utf-8")
        report = self.cli("inspect", "file.py", "--commands", "--json")
        rows = json.loads(report.stdout)["commands"]
        module = ModuleType("_hug_static_cli_fixture")
        sys.modules[module.__name__] = module
        try:
            exec(code, vars(module))  # noqa: S102
            runner = hug.CliRunner(module.app)
            self.assertTrue(module.check())
            self.assertEqual([row["name"] for row in rows], ["ready", "query"])
            for row in rows:
                field = row["parameters"][0]
                response = runner.invoke([row["name"]])
                if row["result"] == "status":
                    self.assertEqual(field["default_source"], "option")
                    self.assertEqual(response.exit_code, int(not field["default"]))
                    self.assertEqual(response.stdout, "")
                else:
                    self.assertEqual(row["result"], "data")
                    self.assertEqual(field["default_source"], "command")
                    self.assertEqual(response.exit_code, 0)
                    self.assertIs(json.loads(response.stdout), field["default"])

        finally:
            del sys.modules[module.__name__]

    def test_run_points_missing_public_modules_to_import_free_discovery(self):
        for target in ("calendar.isleap", "missing.nested.function"):
            with self.subTest(target=target):
                error = self.cli("run", target, "private-argument", status=2).stderr
                self.assertIn("No local module", error)
                self.assertEqual(
                    error.splitlines()[-1].strip(), f"hug library {target} --only"
                )
                self.assertNotIn("--trust-library", error)
                self.assertNotIn("private-argument", error)
        self.assertIn("hug library MODULE.FUNCTION", self.cli("run", "--help").stdout)

    def test_library_hint_does_not_override_local_or_private_diagnostics(self):
        for target in (
            "calculate_shiping",
            "file.calculate_shiping",
            "file.py:missing",
            "unknown._private",
            "_private.public",
            "unknown.bad;name",
        ):
            with self.subTest(target=target):
                error = self.cli("run", target, status=2).stderr
                self.assertNotIn("hug library", error)
        self.assertNotIn(
            "hug library", self.cli("inspect", "calendar.isleap", status=2).stderr
        )

    def test_collection_input_explains_how_to_adapt_the_library(self):
        result = self.cli(
            "web",
            "statistics.mean",
            "--trust-library",
            "--type",
            "data=list[float]",
            status=2,
        )
        self.assertIn("local Python function", result.stderr)
        self.assertIn("sequence", result.stderr)

    def test_inspect_shows_the_python_signature_and_controls(self):
        output = self.cli("inspect", "calculate_shipping").stdout
        self.assertIn("file.py:calculate_shipping", output)
        self.assertIn("(line 6)", output)
        self.assertIn("weight: float", output)
        self.assertIn("international: bool = False", output)
        self.assertIn("checkbox", output)
        self.assertIn("number", output)

    def test_json_uses_relative_identity_and_tracks_a_source_edit(self):
        def inspect():
            output = self.cli("inspect", "file.calculate_shipping", "--json")
            self.assertEqual(output.stderr, "")
            report = json.loads(output.stdout)
            self.assertEqual(report["version"], 1)
            self.assertEqual(report["target"], "file.py:calculate_shipping")
            return report["fields"]

        weight, international = inspect()
        self.assertEqual(weight["name"], "weight")
        self.assertTrue(weight["required"])
        self.assertEqual(weight["type"], "float")
        self.assertEqual(international["control"], "checkbox")
        self.assertFalse(international["required"])
        self.file.write_text(SHIPPING.replace("float", "int"), encoding="utf-8")
        self.assertEqual(inspect()[0]["type"], "int")

    def test_markdown_for_an_explicit_function_ignores_broken_neighbours(self):
        (self.root / "unfinished.py").write_text("def incomplete(", encoding="utf-8")
        error = self.cli("docs", "calculate_shipping", status=2).stderr
        self.assertIn("unfinished.py", error)
        self.assertIn("file.py:name", error)
        docs = self.cli("docs", "file.py:calculate_shipping").stdout
        self.assertTrue(docs.startswith("# calculate_shipping"))
        self.assertIn("Calculate the cost of shipping a package.", docs)
        self.assertNotIn("imaginary_dependency", docs)

    def test_known_text_hints_preserve_the_underlying_type(self):
        self.file.write_text(
            SHIPPING
            + """
from typing import Annotated
import typing
import hug
def create_post(
    email: Annotated[str, hug.Email()],
    title: Annotated[str, hug.NonEmpty()],
    text: Annotated[str, hug.NonEmpty(), hug.TextArea(rows=8)],
    reply: typing.Annotated[str, hug.TextArea()],
    notes: Annotated[str, hug.TextArea(2), hug.NonEmpty()] = "hidden-default",
): pass
""",
            encoding="utf-8",
        )
        raw = self.cli("inspect", "create_post", "--json").stdout
        self.assertNotIn("hidden-default", raw)
        report = json.loads(raw)
        self.assertEqual(
            [field["control"] for field in report["fields"]],
            ["email", "text", "textarea", "textarea", "textarea"],
        )
        for field in report["fields"]:
            self.assertEqual(field["type"], "str")
            self.assertEqual(field["choices"], [])
        self.assertIn("hug.NonEmpty()", report["fields"][1]["reason"])
        for rows in (8, 4, 2):
            self.assertIn(f"hug.TextArea(rows={rows})", report["signature"])
        self.assertIn("textarea", self.cli("inspect", "create_post").stdout)

    def test_nullable_text_requires_input_until_given_a_default(self):
        self.file.write_text(
            SHIPPING
            + """
def browse(query: str | None, cursor: str | None = None,
           label: None | str = "redacted") -> str | None: pass
""",
            encoding="utf-8",
        )
        raw = self.cli("inspect", "browse", "--json").stdout
        self.assertNotIn("redacted", raw)
        report = json.loads(raw)
        self.assertEqual(report["return_type"], "str | None")
        for field in report["fields"]:
            self.assertEqual(field["type"], "str | None")
            self.assertEqual(field["control"], "nullable_text")
        query, cursor, label = report["fields"]
        self.assertTrue(query["required"])
        self.assertIsNone(query["default"])
        self.assertFalse(cursor["required"])
        self.assertEqual(cursor["default"], "None")
        self.assertFalse(label["required"])
        self.assertIsNone(label["default"])

    def test_dynamic_or_incompatible_text_hints_do_not_leak_source(self):
        self.file.write_text(
            SHIPPING
            + """
def report(
    dynamic: Annotated[str, hug.TextArea(rows=read("sentinel"))],
    invalid: Annotated[int, hug.TextArea()],
    empty: Annotated[str, hug.TextArea(rows=0)],
    repeated: Annotated[str, hug.NonEmpty(), hug.NonEmpty()],
    conflict: Annotated[str, hug.Email(), hug.TextArea()],
    custom: Annotated[str, other.Email()],
    secret: Annotated[str, hug.TextArea(rows=9876)],
    _private: Annotated[str, hug.TextArea(rows=8765)],
    alternative: str | compute("sentinel"),
): pass
""",
            encoding="utf-8",
        )
        for args in (("inspect", "report", "--json"), ("docs", "report"), ("list",)):
            output = self.cli(*args).stdout
            for private in ("sentinel", "9876", "8765", "_private"):
                self.assertNotIn(private, output)
        fields = json.loads(self.cli("inspect", "report", "--json").stdout)["fields"]
        for field in fields:
            self.assertIsNone(field["control"])
            self.assertIsNone(field["type"])

    def test_namesakes_never_choose_an_arbitrary_module(self):
        (self.root / "other.py").write_text(SHIPPING, encoding="utf-8")
        for action in ("inspect", "docs", "run", "ui"):
            with self.subTest(action=action):
                error = self.cli(action, "calculate_shipping", status=2).stderr
                self.assertLess(
                    error.index("file.py:calculate_shipping"),
                    error.index("other.py:calculate_shipping"),
                )
        self.cli("inspect", "other.py:calculate_shipping")

    def test_empty_directory_suggests_creation_without_opening_studio(self):
        self.file.unlink()
        for action in ("ui", "web"):
            with self.subTest(action=action):
                error = self.cli(action, ".", status=2).stderr
                self.assertIn("No public functions found", error)
                self.assertIn("hug studio", error)
                self.assertEqual(
                    error.splitlines()[-2:], ["  hug design .", "  hug design --web ."]
                )
                self.assertEqual(list(self.root.iterdir()), [])

    def test_module_exports_and_private_helpers(self):
        self.file.write_text(
            SHIPPING + "\n__all__ = []\ndef _helper(): pass\n", encoding="utf-8"
        )
        for target in ("calculate_shipping", "_helper"):
            for action in ("docs", "inspect", "ui"):
                with self.subTest(action=action, target=target):
                    self.cli(action, target, status=2)
            self.cli("docs", f"file.py:{target}", status=2)
            self.cli("ui", "--no-open", f"file.py:{target}", status=2)
            self.cli("inspect", f"file.py:{target}")
        self.assertIn(
            "No public functions", self.cli("ui", "--no-open", ".", status=2).stderr
        )

    def test_dynamic_exports_and_duplicate_definitions_are_errors(self):
        self.file.write_text(SHIPPING + "\n__all__ = compute()\n", encoding="utf-8")
        error = self.cli("inspect", "calculate_shipping", status=2).stderr
        self.assertIn("__all__", error)
        self.file.write_text(SHIPPING + SHIPPING, encoding="utf-8")
        error = self.cli("ui", "--no-open", "file.py", status=2).stderr
        self.assertIn("distinct names", error)

    def test_page_chooser_explains_web_launch_without_importing(self):
        help_text = self.cli("ui", "--help").stdout
        self.assertIn("bare FILE.py opens a declared page app", help_text)
        self.assertIn("hug web FILE.py", help_text)
        source = SHIPPING + '\nimport hug\n@hug.page("/")\ndef home(): pass\n'
        for exports, expected in (
            ("", "Choose a function"),
            ("__all__ = []", "No public functions"),
        ):
            with self.subTest(exports=exports):
                self.file.write_text(source + exports, encoding="utf-8")
                error = self.cli("ui", "--no-open", "file.py", status=2).stderr
                self.assertIn(expected, error)
                self.assertIn('trust this file and it registers @hug.page("/")', error)
                self.assertIn("  hug web file.py\n", error)
                if exports:
                    self.assertNotIn("home", error)
                preview = self.cli("ui", "--preview", "file.py")
                self.assertIn("page / <- file.py:home", preview.stdout)
                error = self.cli("ui", ".", status=2).stderr
                self.assertNotIn("hug web", error)

    def test_adaptive_launch_needs_python_but_preview_stays_static(self):
        self.file.write_text(SHIPPING + "\ndef second(): pass\n", encoding="utf-8")
        error = self.cli("ui", "file.py", status=2).stderr
        self.assertIn("HUG_PYTHON", error)
        self.assertNotIn("Choose a function", error)
        preview = self.cli("ui", "--preview", "file.py")
        self.assertIn("ui inferred", preview.stdout)
        self.assertIn("file.py:second", preview.stdout)
        self.assertNotIn("missing-python", preview.stderr)
        other = self.root / "demo & more.py"
        other.write_text(SHIPPING + "\n__all__ = []\n", encoding="utf-8")
        error = self.cli("ui", other.name, status=2).stderr
        self.assertIn("hug web FILE.py", error)
        self.assertNotIn(other.name, error)

    def test_invalid_desktop_start_page_is_rejected_before_import(self):
        self.assertIn("--page /review", self.cli("ui", "--help").stdout)
        for args in [
            ["--no-open", "--page", "/review", "file.py"],
            ["--web", "--page", "/review", "file.py"],
            ["--native", "--page", "/review", "calculate_shipping"],
            ["--native", "file.py", "--page"],
            ["--native", "file.py", "--page", "/review", "--page", "/other"],
            *(
                ["--native", "--page", value, "file.py"]
                for value in (
                    "review",
                    "//example",
                    "/{id}",
                    "/a?q=hidden",
                    "/a#hidden",
                    "/a/..",
                )
            ),
        ]:
            with self.subTest(args=args):
                error = self.cli("ui", *args, status=2).stderr
                self.assertRegex(error, "--page|Unexpected argument")
                self.assertNotIn("missing-python", error)
                self.assertNotIn("hidden", error)

    def test_single_authored_page_explains_the_application_before_import(self):
        self.file.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            'import hug\n@hug.page("/")\ndef home(): return hug.heading("Welcome")\n',
            encoding="utf-8",
        )
        error = self.cli("ui", "file.py", "--no-open", status=2).stderr
        self.assertIn("only public function declares a page", error)
        self.assertIn("hug web file.py", error)
        self.assertNotIn("Choose a function", error)
        self.assertNotIn("missing-python", error)

    def test_raw_defaults_and_private_fields_are_never_rendered(self):
        self.file.write_text(
            'def report(value=get("sentinel"), token=987654, _hidden=4): pass',
            encoding="utf-8",
        )
        for args in (
            ("inspect", "report"),
            ("inspect", "report", "--json"),
            ("docs", "report"),
        ):
            output = self.cli(*args).stdout
            for private in ("_hidden", "sentinel", "987654"):
                self.assertNotIn(private, output)

    def test_secret_literal_choices_do_not_repeat_redacted_defaults(self):
        self.file.write_text(
            '''from typing import Literal
def ship(API_KEY: Literal["sensitive-choice", "other-key"] = "sensitive-choice",
         account_pin=947203, otp=782493, passcode=782113, key=937183, hockey=42,
         shipping_days=5, speed: Literal["standard", "express"]="standard"):
    """Choose a delivery speed."""
''',
            encoding="utf-8",
        )
        for args in (
            ("inspect", "ship"),
            ("inspect", "ship", "--json"),
            ("inspect", "file.py", "--json"),
            ("list",),
            ("list", "--json"),
            ("docs", "ship"),
        ):
            with self.subTest(args=args):
                result = self.cli(*args)
                for private in (
                    "sensitive-choice",
                    "other-key",
                    "947203",
                    "782493",
                    "782113",
                    "937183",
                ):
                    self.assertNotIn(private, result.stdout + result.stderr)
                for visible in (
                    "shipping_days = 5",
                    "hockey = 42",
                    "express",
                    "Choose a delivery speed.",
                ):
                    self.assertIn(visible, result.stdout)
        fields = json.loads(self.cli("inspect", "ship", "--json").stdout)["fields"]
        for field in fields[:4]:
            self.assertIsNone(field["control"])
        self.assertEqual(fields[4]["control"], "number")
        self.assertEqual(fields[4]["type"], "int")
        self.assertNotIn("literal_default", fields[4])
        self.assertIsNone(fields[0]["type"])
        self.assertIn("custom interface", fields[0]["reason"])
        self.assertEqual(fields[-1]["control"], "select")

    def test_each_command_explains_its_own_usage_offline(self):
        for command in self.cli("completion", "--", "").stdout.splitlines():
            with self.subTest(command=command):
                self.assertIn(f"hug {command} ", self.cli(command, "--help").stdout)
        self.assertIn("--openapi", self.cli("inspect", "--runtime", "--help").stdout)
        self.assertIn("hug dev FILE.py", self.cli("dev", status=2).stderr)

    def test_completion_uses_source_only_and_skips_namesakes(self):
        def complete(*words):
            return self.cli("completion", "--", *words).stdout.splitlines()

        self.assertEqual(complete("ins"), ["inspect", "install"])
        self.assertEqual(complete("ui", "calc"), ["calculate_shipping"])
        self.assertEqual(
            complete("run", "calculate_shipping", "--int"), ["--international"]
        )
        self.assertIn("--no-international", complete("run", "calculate_shipping", "--"))
        self.assertNotIn("--weight", complete("run", "calculate_shipping", "--"))
        other = self.root / "second.py"
        other.write_text(SHIPPING + "\ndef _hidden(): pass\n")
        self.assertEqual(complete("ui", "calc"), [])
        self.assertEqual(complete("ui", "_"), [])
        other.write_text(
            "__all__ = ['search']\ndef search(tag:list[str], count:int | None, *, page_size:int): pass\ndef omitted(): pass\n"
        )
        self.assertEqual(
            complete("run", "search", "--"),
            [
                "--aws",
                "--count",
                "--help",
                "--null-count",
                "--on",
                "--page-size",
                "--tag",
            ],
        )
        self.assertEqual(complete("run", "omit"), [])
        self.cli("docs", ".", "--build", "site")
        index = (self.root / "site/_hug/index.js").read_text()
        for flag in ("--count", "--page-size", "--tag"):
            self.assertIn(flag, index)
        other.write_text("def incomplete(")
        self.assertEqual(complete("ui", "calc"), [])

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
    def test_completion_script_in_a_clean_shell(self):
        script = self.cli("completion", "bash").stdout
        bash = shutil.which("bash")
        result = subprocess.run(
            [
                bash,
                "--noprofile",
                "--norc",
                "-c",
                script
                + """
COMP_WORDS=(hug ui calc)
COMP_CWORD=2
_hug_complete
printf '%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(hug run calculate_shipping 10 --int)
COMP_CWORD=4
_hug_complete
printf '%s\\n' "${COMPREPLY[@]}"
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
            result.stdout.splitlines(), ["calculate_shipping", "--international"]
        )
        self.assertFalse((self.root / "imported").exists())

    def test_mounted_batch_with_local_and_imported_functions(self):
        (self.root / "ops.py").write_text("def imported(): return 'external'\n")
        self.file.write_text("""import hug
from ops import imported
app=hug.Group()
def local(): return 'local'
def other(): return 'other'
app.cli(local, imported)
app.cli('more')(other)
hug.mount(app)
""")
        for name, expected in (
            ("local", "local"),
            ("imported", "external"),
            ("more", "other"),
        ):
            result = subprocess.run(
                [self.binary, "run", "file.py", name],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                (result.returncode, result.stdout), (0, expected + "\n"), result
            )


if __name__ == "__main__":
    unittest.main()

"""Installed static tools operate even when the application cannot be imported."""

import json
import os
import subprocess
import sysconfig
import tempfile
import unittest
from pathlib import Path

BOARD = """from pathlib import Path
Path("imported").touch()
import missing_package
import hug

@hug.ui("/board")
def create_post(email: str, text: str, _secret="never-render"):
    pass

@hug.post(path="/board")
def archive(): pass

def home():
    return hug.form(create_post, clear_on_success=["message"], focus_on_success="text")
"""


class CheckTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory(prefix="hug checks ")
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        scripts = Path(sysconfig.get_path("scripts"))
        default = scripts / ("hug.exe" if os.name == "nt" else "hug")
        self.binary = Path(os.environ.get("HUG_BIN", default)).resolve()
        self.file = self.root / "board.py"
        self.write(BOARD)

    def write(self, text):
        self.file.write_text(text, encoding="utf-8")

    def cli(self, *args, status=0):
        result = subprocess.run(
            [self.binary, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=str(self.root / "missing"), PATH=""),
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertFalse((self.root / "imported").exists())
        self.assertNotIn("never-render", result.stdout + result.stderr)
        if "--json" in args and status != 2:
            self.assertEqual(result.stderr, "")
        return result

    def diagnostics(self, *options, status=0):
        result = self.cli("check", *options, "board.py", "--json", status=status)
        data = json.loads(result.stdout)
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["evidence"], "source")
        return data["diagnostics"]

    def test_conflicts_and_form_fields_have_matching_reports(self):
        human = self.cli("check", "board.py", status=1)
        self.assertEqual(human.stdout, "")
        self.assertIn("No application code ran", human.stderr)
        route, form = self.diagnostics(status=1)
        for finding in [route, form]:
            self.assertEqual(finding["file"], "board.py")
            self.assertEqual(finding["severity"], "error")
            for key in ("code", "correction", "reason", "severity"):
                self.assertIn(finding[key], human.stderr)
            self.assertIn(
                f"board.py:{finding['line']}:{finding['column']}", human.stderr
            )
        self.assertEqual(route["code"], "HUG-ROUTE-001")
        self.assertIn("POST", route["reason"])
        self.assertEqual((route["line"], route["related"]["line"]), (10, 6))
        self.assertEqual(form["code"], "HUG-FORM-001")
        self.assertIn("message", form["reason"])
        self.assertIn("text", form["correction"])
        self.assertNotIn("_secret", form["correction"])
        self.assertEqual((form["line"], form["related"]["line"]), (14, 7))
        self.write(
            BOARD.replace('path="/board"', 'path="/archive"').replace("message", "text")
        )
        self.assertEqual(self.diagnostics("--strict"), [])

    def test_record_type_mistakes_are_located_without_exposing_values(self):
        source = """from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from pathlib import Path
Path("imported").touch()
Kind: Literal["never-render", "test"]

@dataclass
class Entry:
    kind: Kind
    recorded: datetime.now
    tag: MissingTag

_entries: list[Entries] = []
"""
        self.write(source)
        issues = self.diagnostics()
        self.assertEqual(self.diagnostics("--strict", status=1), issues)
        self.assertEqual(
            [(issue["code"], issue["line"]) for issue in issues],
            [
                ("HUG-RECORD-001", 6),
                ("HUG-RECORD-003", 11),
                ("HUG-RECORD-004", 12),
                ("HUG-RECORD-002", 14),
            ],
        )
        human = self.cli("check", "--strict", "board.py", status=1).stderr
        for issue in issues:
            self.assertIn(issue["correction"], human)
            self.assertEqual(issue["severity"], "unresolved")
        self.assertNotIn("_entries", human)
        self.write(
            source.replace("Kind:", "Kind =")
            .replace(
                "datetime.now",
                "datetime = field(default_factory=datetime.now, init=False)",
            )
            .replace("MissingTag", "str")
            .replace("Entries", "Entry")
        )
        self.assertEqual(self.diagnostics("--strict"), [])

    def test_computed_facts_remain_unresolved_and_strict_changes_the_exit(self):
        self.write(
            BOARD.replace('@hug.ui("/board")', "@hug.ui(get_path())").replace(
                '["message"]', "get_fields()"
            )
            + "__all__ = exports()\n"
        )
        findings = self.diagnostics()
        self.assertEqual(findings, self.diagnostics("--strict", status=1))
        self.assertEqual(
            [d["code"] for d in findings],
            ["HUG-ROUTE-002", "HUG-FORM-002", "HUG-EXPORT-002"],
        )
        self.assertTrue(all(d["severity"] == "unresolved" for d in findings))

    def test_missing_function_in_the_offline_shipping_site(self):
        site = (
            Path(__file__).resolve().parents[1]
            / "research/usability/fixtures/registered.py"
        ).read_text(encoding="utf-8")
        self.write(site)
        self.assertEqual(self.diagnostics("--strict"), [])
        working = 'hug.ui("/calculator")(calculate_shipping)'
        self.write(site.replace(working, 'hug.ui("/calculator")'))
        (finding,) = self.diagnostics(status=1)
        self.assertEqual(finding["code"], "HUG-BINDING-001")
        self.assertEqual(finding["severity"], "error")
        self.assertEqual(finding["line"], site.splitlines().index(working) + 1)
        human = self.cli("check", "board.py", status=1)
        self.assertIn(finding["correction"], human.stderr)
        self.assertIn("@hug.ui", finding["correction"])
        self.assertIn(working, self.cli("check", "--help").stdout)

    def test_discarded_registrations_do_not_echo_options(self):
        for kind in ("ui", "page", "get", "post", "stream", "cli"):
            with self.subTest(kind=kind):
                self.write(
                    'open("imported", "w").close()\n'
                    f'hug.{kind}("/never-render")\n'
                    f'bind = hug.{kind}("/later")\n'
                    "bind(action)\n"
                )
                (finding,) = self.diagnostics(status=1)
                self.assertEqual(finding["code"], "HUG-BINDING-001")
                self.assertEqual(finding["line"], 2)
                self.assertIn(f"@hug.{kind}", finding["correction"])

    def test_saved_form_uses_public_sibling_fields_without_importing(self):
        actions = self.root / "actions.py"
        actions.write_text(
            'open("imported", "w").close()\n'
            "import missing_package\n"
            'def create(text: str, *, café: str, _key="never-render"): pass\n',
            encoding="utf-8",
        )
        page = (
            "from actions import create as send\n"
            "import hug\n"
            '@hug.page("/")\n'
            "def home():\n"
            '    return hug.form(send, clear_on_success=["text"], focus_on_success="café")\n'
        )
        self.write(page)
        self.assertEqual(self.diagnostics("--strict"), [])
        actions.write_text(
            'def create(text: str, *, title: str, _key="never-render"): pass\n',
            encoding="utf-8",
        )
        (issue,) = self.diagnostics(status=1)
        self.assertEqual(issue["code"], "HUG-FORM-001")
        self.assertEqual(issue["line"], 5)
        self.assertEqual(issue["related"]["line"], 1)
        self.assertIn("title", issue["correction"])
        self.assertNotIn("_key", issue["correction"])
        self.write(page.replace("café", "title"))
        self.assertEqual(self.diagnostics("--strict"), [])

    def test_imported_action_rename_points_to_both_options_and_public_signature(self):
        (self.root / "actions.py").write_text(
            'open("imported", "w").close()\n'
            "def recent_posts(): pass\n"
            "\n"
            'def create_post(email: str, message_body: str, *, _key="never-render"): pass\n',
            encoding="utf-8",
        )
        page = (
            "import hug\n"
            "from actions import create_post as send, recent_posts\n"
            '@hug.page("/")\n'
            "def home():\n"
            "    composer = hug.form(send,\n"
            '        clear_on_success=["text"],\n'
            '        focus_on_success="text",\n'
            "    )\n"
            "    return hug.column(composer, hug.table(recent_posts, "
            'columns=["text"], refresh_on=composer.success))\n'
        )
        self.write(page)
        human = self.cli("check", "--strict", "board.py", status=1).stderr
        issues = self.diagnostics("--strict", status=1)
        self.assertEqual([issue["line"] for issue in issues], [6, 7])
        for option, issue in zip(
            ("clear_on_success", "focus_on_success"), issues, strict=True
        ):
            self.assertEqual(issue["code"], "HUG-FORM-001")
            self.assertEqual(issue["related"]["line"], 2)
            self.assertIn(option, issue["reason"])
            self.assertIn("create_post in actions.py:4", issue["correction"])
            self.assertIn("email, message_body", issue["correction"])
            self.assertNotIn("_key", issue["correction"])
            self.assertIn(issue["correction"], human)
        self.write(page.replace('"text"', '"message_body"', 2))
        self.assertEqual(self.diagnostics("--strict"), [])

    def test_form_literal_does_not_echo_private_names_or_arbitrary_text(self):
        for literal in [
            "_key",
            "address._secret",
            "never-render",
            "never-render\nvalue",
        ]:
            with self.subTest(literal=literal):
                self.write(
                    "def create(email: str): pass\n"
                    f"hug.form(create, focus_on_success={literal!r})\n"
                )
                (finding,) = self.diagnostics(status=1)
                self.assertEqual(finding["code"], "HUG-FORM-001")
                self.assertIn("focus_on_success", finding["reason"])
                self.assertNotIn(literal, finding["reason"])
                self.assertNotIn(
                    literal, self.cli("check", "board.py", status=1).stderr
                )

    def test_unsafe_or_ambiguous_siblings_stay_unresolved(self):
        actions = self.root / "actions.py"
        page = 'from actions import send\ndef page():\n    return hug.form(send, focus_on_success="text")\n'
        function = "def send(text: str): pass\n"

        def unresolved():
            (finding,) = self.diagnostics("--strict", status=1)
            self.assertEqual(finding["code"], "HUG-FORM-002")
            self.assertEqual(finding["severity"], "unresolved")

        self.write(page)
        unresolved()
        for source in (
            "def send(",
            "__all__ = []\n" + function,
            "@decorate\n" + function,
            function + "send = other\n",
            function + function,
            "from elsewhere import send\n",
        ):
            with self.subTest(source=source):
                actions.write_text(source, encoding="utf-8")
                unresolved()
        actions.write_text(function, encoding="utf-8")
        for changed in (
            "def send(other): pass\n" + page,
            page.replace("page()", "page(send)"),
            page.replace("    return", "    send = other\n    return"),
            page.replace("    return", "    def send(other): pass\n    return"),
            page.replace("    return", "    from other import send\n    return"),
            page + "from other import *\n",
            page + "if enabled:\n    send = alternate\n",
        ):
            with self.subTest(changed=changed):
                self.write(changed)
                unresolved()
        self.write(page)
        (self.root / "__init__.py").touch()
        unresolved()
        (self.root / "__init__.py").unlink()
        (self.root / "actions").mkdir()
        unresolved()

    @unittest.skipUnless(os.name == "posix", "symlink creation")
    def test_form_does_not_follow_sibling_symlink(self):
        origin = self.root / "other.py"
        origin.write_text("def send(text): pass\n")
        (self.root / "actions.py").symlink_to(origin)
        self.write(
            'from actions import send\nhug.form(send, focus_on_success="text")\n'
        )
        (finding,) = self.diagnostics()
        self.assertEqual(finding["code"], "HUG-FORM-002")

    def test_export_errors_syntax_and_unicode_spans(self):
        line = 'π = 1; __all__ = ["item", "item"]'
        self.write(f"def item(): pass\n{line}")
        (export,) = self.diagnostics(status=1)
        self.assertEqual(export["code"], "HUG-EXPORT-001")
        self.assertEqual(export["line"], 2)
        self.assertEqual(export["column"], line.rindex('"item"') + 1)
        self.assertEqual(export["end_column"], len(line))
        self.write("def item(): pass\ndef item(): pass")
        (duplicate,) = self.diagnostics(status=1)
        self.assertEqual(duplicate["code"], "HUG-SOURCE-002")
        self.write("def item(")
        (syntax,) = self.diagnostics(status=1)
        self.assertEqual(syntax["code"], "HUG-SOURCE-001")

    def test_private_and_duplicate_selections(self):
        self.write(
            '@hug.get("/directory", include=["name", "_private", "name"])\n'
            "def directory(): pass"
        )
        private, duplicate = self.diagnostics(status=1)
        self.assertEqual(private["code"], "HUG-OUTPUT-001")
        self.assertIn("private", private["reason"])
        self.assertIn("twice", duplicate["reason"])
        self.assertLess(duplicate["related"]["column"], duplicate["column"])

    def test_list_is_deterministic_and_respects_public_names(self):
        self.write(BOARD + 'def _private(): pass\n__all__ = ["home", "create_post"]')
        (self.root / "a.py").write_text("def home(): pass", encoding="utf-8")
        tree = self.cli("list", "--json").stdout
        self.assertEqual(tree, self.cli("list", ".", "--json").stdout)
        functions = json.loads(tree)["functions"]
        self.assertEqual(
            [f["target"] for f in functions],
            ["a.py:home", "board.py:create_post", "board.py:home"],
        )
        for command in ("inspect", "list"):
            report = self.cli(command, "board.py", "--json").stdout
            self.assertEqual(json.loads(report)["functions"], functions[1:])
        self.assertIn("board.py:create_post(", self.cli("list").stdout)

    def test_classes_are_source_references_only(self):
        code = """from pathlib import Path
Path("imported").touch()
from missing import Imported
class _Hidden: pass
class Replaced: pass
Replaced = 3
class Removed: pass
del Removed
class Post:
    "never-render"
    def method(self): pass
def read(): pass
class Draft: pass
class Draft: pass
"""
        self.write(code)
        info = json.loads(self.cli("list", "--json").stdout)
        self.assertEqual([f["name"] for f in info["functions"]], ["read"])
        self.assertEqual(
            info["classes"],
            [
                {"name": "Post", "file": "board.py", "line": 9, "evidence": "source"},
                {"name": "Draft", "file": "board.py", "line": 14, "evidence": "source"},
            ],
        )
        self.assertIn("class Post (line 9)", self.cli("list", "board.py").stdout)
        self.assertEqual(self.cli("run", "Post", status=2).stdout, "")
        for exports, names in [
            ('["Post", "Imported", "_Hidden"]', ["Post"]),
            ("[]", []),
        ]:
            self.write(code + "__all__ = " + exports)
            for command in ("list", "inspect"):
                report = json.loads(self.cli(command, "board.py", "--json").stdout)
                self.assertEqual([c["name"] for c in report["classes"]], names)
                self.assertFalse(report["functions"])
        self.write(code + "__all__ = names()")
        self.cli("list", "--json", status=2)

    def test_terminal_shows_eligible_output_fields_without_values(self):
        code = """from dataclasses import dataclass
@dataclass
class Post:
    _email: str
    text: str
def read() -> list[Post]: raise RuntimeError("never-render")
"""
        self.write(code)
        for command in ("inspect", "docs"):
            output = self.cli(command, "read").stdout
            self.assertIn("text   str", output)
            self.assertNotIn("_email", output)
            self.assertIn("before interface selection", output)
        self.write(code.replace("text: str", "_text: str"))
        self.assertIn("(none)", self.cli("inspect", "read").stdout)
        self.write(code.replace("text: str", "text: Unknown"))
        self.assertNotIn("Public record fields", self.cli("inspect", "read").stdout)

    def test_companion_rename_is_opt_in_and_never_runs_or_rewrites(self):
        self.write("""from pathlib import Path
Path("imported").touch()
def quote(mass: float): pass
def _private(): pass
def excluded(): pass
class Parcel: pass
__all__ = ["quote", "Parcel"]
""")
        for name in ("_private", "excluded", "missing", "Parcel"):
            (self.root / f"board.{name}.examples.json").write_text("never-render")
        self.assertEqual(self.diagnostics("--strict", "--examples"), [])
        sidecar = self.root / "board.quote.examples.json"
        case = {
            "id": "zero",
            "inputs": {"weight": 1734},
            "expectation": {"kind": "returns", "value": "never-render"},
        }
        reviewed = json.dumps({"version": 1, "cases": [case]})
        sidecar.write_text(reviewed)
        self.assertEqual(self.diagnostics("--strict"), [])
        (issue,) = self.diagnostics("--examples", status=1)
        self.assertEqual(issue["code"], "HUG-EXAMPLE-003")
        self.assertEqual(issue["severity"], "error")
        self.assertEqual((issue["line"], issue["column"]), (3, 5))
        self.assertIn(sidecar.name, issue["reason"])
        self.assertIn("weight", issue["correction"])
        self.assertIn("mass", issue["correction"])
        human = self.cli("check", "board.py", "--strict", "--examples", status=1)
        self.assertIn(issue["correction"], human.stderr)
        self.assertNotIn("1734", human.stderr)
        self.assertEqual(sidecar.read_text(), reviewed)
        sidecar.write_text(reviewed.replace("weight", "mass"))
        (note,) = self.diagnostics("--strict", "--examples")
        self.assertEqual((note["code"], note["severity"]), ("HUG-EXAMPLE-004", "note"))
        self.assertNotIn("1734", str(note))
        sidecar.write_text(reviewed.replace("weight", "mass").replace("1734", "1734.0"))
        self.assertEqual(self.diagnostics("--strict", "--examples"), [])
        sidecar.write_text(reviewed.replace("weight", "api_token"))
        self.assertNotIn("api_token", str(self.diagnostics("--examples", status=1)))

    def test_companion_conflicts_and_source_errors_are_reported_once(self):
        source = """import hug
@hug.example(mass=1).returns(9)
def quote(mass: float): pass
"""
        self.write(source)
        sidecar = self.root / "board.quote.examples.json"
        sidecar.write_text(
            '{"version":1,"cases":[{"id":"one","inputs":{"mass":1},"expectation":{"kind":"input"}}]}'
        )
        (issue,) = self.diagnostics("--examples", status=1)
        self.assertEqual(issue["code"], "HUG-EXAMPLE-003")
        self.assertIn("case 1", issue["correction"])
        sidecar.write_text("never-render")
        self.diagnostics("--examples", status=1)
        self.write(source.replace("@hug.example", "@hug.get('/quote')\n@hug.example"))
        (issue,) = self.diagnostics("--examples", status=1)
        self.assertIn("Cannot reuse examples for quote", issue["reason"])
        self.write(source)
        sidecar.unlink()
        sidecar.mkdir()
        (issue,) = self.diagnostics("--examples", status=1)
        self.assertIn("regular UTF-8", issue["correction"])
        sidecar.rmdir()
        for change in (
            source.replace("mass=1", "other=1"),
            source + "def quote(): pass",
            source + "def broken(",
            "# /// script\n# dependencies = 1\n# ///\n" + source,
        ):
            self.write(change)
            self.assertEqual(
                self.diagnostics(status=1), self.diagnostics("--examples", status=1)
            )

    def test_companion_check_requires_a_saved_source(self):
        for option in ("--runtime", "--stdin"):
            message = self.cli("check", option, "board.py", "--examples", status=2)
            self.assertIn("--examples", message.stderr)
            self.assertIn(option, message.stderr)
        self.cli("check", "--examples", "--examples", "board.py", status=2)
        self.write("def quote(): pass\n__all__ = names()")
        findings = self.diagnostics("--examples")
        self.assertEqual(findings[0]["severity"], "unresolved")
        self.assertEqual(findings, self.diagnostics("--strict", "--examples", status=1))

    def test_help_and_invalid_invocations(self):
        for command in ["check", "list"]:
            self.assertIn("Usage:", self.cli(command, "--help").stdout)
        for args in [
            ("check",),
            ("check", "--runtime", "board.py"),
            ("list", "--strict"),
            ("check", "missing.py"),
            ("list", "a.py", "b.py"),
        ]:
            with self.subTest(args=args):
                result = self.cli(*args, status=2)
                self.assertTrue(result.stderr)
                self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()

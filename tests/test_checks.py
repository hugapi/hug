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

"""Inspect source and preferences without any working Python interpreter."""

import json
import unittest

import test_static_cli

SOURCE = '''
from pathlib import Path
Path("imported").touch()

def _private(hidden: str): return hidden

def greeting(name): return name

def record(task: str, note: str = "private-marker"):
    """Do not copy descriptions into the report. private-marker"""
    Path("called").touch()

def review(cursor: str | None = None, limit: int = 20):
    Path("called").touch()

def change(entry: int, revision: int, value: str):
    Path("called").touch()

def requires_actor(_actor: str, text: str):
    raise PermissionError
'''


class LayoutInspection(unittest.TestCase):
    setUp = test_static_cli.StaticCliTests.setUp
    cli = test_static_cli.StaticCliTests.cli

    def report(self):
        result = self.cli("inspect", "file.py", "--layout", "--json")
        self.assertEqual(result.stderr, "")
        self.assertFalse((self.root / "called").exists())
        for hidden in ("private-marker", "_private", "_actor:", str(self.root)):
            self.assertNotIn(hidden, result.stdout)
        return json.loads(result.stdout)

    def test_explain_with_inert_hints_and_reversible_grouping(self):
        self.file.write_text(SOURCE, encoding="utf-8")
        original = self.report()
        self.assertEqual(original["evidence"], "source")
        self.assertEqual(original["layout"], "grid")
        self.assertEqual(
            original["sections"],
            [{"label": None, "names": ["record", "review", "change"]}],
        )
        self.assertEqual(
            [(n["name"], n["kind"]) for n in original["notes"]],
            [
                ("greeting", "excluded"),
                ("review", "reader"),
                ("change", "correction"),
                ("requires_actor", "excluded"),
            ],
        )
        self.assertIn("literal text", original["notes"][0]["reason"])
        self.assertNotIn("literal text", original["notes"][-1]["reason"])
        settings = self.root / "hug.layout.toml"
        self.assertFalse(settings.exists())
        saved = """[project]
layout = "stack"
[modules."file.py"]
order = ["file.py:change"]
hidden = ["file.py:review"]
groups = {"file.py:change" = "Corrections", "file.py:record" = "New"}
"""
        settings.write_text(saved, encoding="utf-8")
        changed = self.report()
        self.assertEqual(changed["layout"], "stack")
        self.assertEqual(changed["layout_source"], "project")
        self.assertEqual(changed["order_sources"], ["file.py"])
        self.assertEqual(
            changed["sections"],
            [
                {"label": "Corrections", "names": ["change"]},
                {"label": "New", "names": ["record"]},
            ],
        )
        self.assertEqual(changed["notes"][1]["kind"], "hidden")
        text = self.cli("inspect", "file.py", "--layout").stdout
        self.assertIn("Corrections · change", text)
        self.assertIn("review (hidden)", text)
        self.assertNotIn("private-marker", text)
        self.assertEqual(settings.read_text(encoding="utf-8"), saved)
        self.assertEqual(self.file.read_text(encoding="utf-8"), SOURCE)
        settings.unlink()
        self.assertEqual(self.report(), original)
        self.file.write_text(SOURCE.replace("greeting(name)", "greeting(name: str)"))
        self.assertEqual(self.report()["sections"][0]["names"][0], "greeting")

    def test_registered_modules_do_not_detach_tools_or_reveal_access_details(self):
        for decorator in ("page", "post"):
            registration = f"""
import hug
@hug.{decorator}("/private-marker", provide={{"_actor": _private}})
def _guard(*, _actor): return _actor
"""
            with self.subTest(decorator=decorator):
                self.file.write_text(SOURCE + registration)
                result = self.report()
                self.assertIsNone(result["layout"])
                self.assertEqual(result["sections"], [])
                self.assertEqual(result["notes"], [])
                self.assertIn("authored", result["reason"])
                self.assertNotIn("_guard", str(result))

    def test_no_eligible_functions_and_invalid_settings(self):
        self.file.write_text("def echo(name): return name\n")
        self.assertIsNone(self.report()["layout"])
        self.file.write_text("def echo(name: str): return name\n")
        self.assertEqual(self.report()["layout"], "single")
        settings = self.root / "hug.layout.toml"
        settings.write_text('[modules."file.py"]\nhidden=["file.py:echo"]')
        hidden = self.report()
        self.assertEqual(hidden["sections"], [])
        self.assertIsNone(hidden["layout"])
        self.assertEqual(hidden["notes"][0]["kind"], "hidden")
        settings.write_text('[modules."file.py"]\nhidden=["file.py:missing"]')
        error = self.cli("inspect", "file.py", "--layout", "--json", status=2)
        self.assertIn("hidden", error.stderr)

    def test_options_and_completion(self):
        self.assertIn("--layout", self.cli("inspect", "--help").stdout)
        for args in (
            ("file.py", "--examples"),
            ("file.py", "--presentation"),
            ("file.py", "--layout"),
            ("file.py", "--against", "missing.json"),
            ("--runtime", "file.py"),
            (".",),
            ("calculate_shipping",),
        ):
            with self.subTest(args=args):
                self.cli("inspect", *args, "--layout", status=2)
        complete = ("completion", "--", "inspect", "file.py")
        self.assertEqual(
            self.cli(*complete, "--").stdout.splitlines(),
            ["--data", "--json", "--layout"],
        )
        self.assertEqual(
            self.cli(*complete, "--layout", "--").stdout.splitlines(), ["--json"]
        )
        self.assertEqual(self.cli(*complete, "--layout", "--json", "--").stdout, "")

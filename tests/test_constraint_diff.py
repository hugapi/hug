"""Source review should catch removal of a field check before a write."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG


class ConstraintDiff(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.script = self.root / "app.py"

    def command(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable if args[0] == "run" else "missing"
            ),
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("private-canary", result.stderr + result.stdout)
        return result.stderr if status == 2 else result.stdout

    def export(self, name, source, function="quote"):
        self.script.write_text(source, encoding="utf-8")
        text = self.command("inspect", function, "--json")
        (self.root / name).write_text(text, encoding="utf-8")
        return json.loads(text)

    def compare(self, a="before.json", b="after.json", *, status=1):
        return json.loads(
            self.command("diff", "--strict", "--json", a, b, status=status)
        )["changes"]

    def test_board_accepts_blank_posts_only_after_reviewable_rule_removal(self):
        source = (
            Path(__file__).resolve().parents[1] / "examples/board/board.py"
        ).read_text(encoding="utf-8")
        command = ("run", "create_post", "ada@example.org", "   ")
        before = self.export("before.json", source, "create_post")
        self.assertEqual(
            [field["validation"] for field in before["fields"]], ["email", "nonempty"]
        )
        self.assertIn("text / empty", self.command(*command, status=2))
        database = self.root / "board.sqlite3"
        self.assertFalse(database.exists())
        after = self.export(
            "after.json",
            source.replace("Annotated[str, hug.NonEmpty()]", "str"),
            "create_post",
        )
        self.assertEqual(after["fields"][1]["validation"], "plain")
        (change,) = self.compare()
        self.assertEqual((change["field"], change["kind"]), ("text", "validation"))
        self.assertTrue(change["review"])
        local = self.command(
            "inspect", "create_post", "--against", "before.json", "--strict", status=1
        )
        self.assertIn("nonempty to plain", local)
        self.assertFalse(database.exists())
        self.command(*command)
        self.assertTrue(database.exists())

    def test_nested_email_check_and_nullable_textarea_survive_projection(self):
        source = """import typing
import hug
from dataclasses import dataclass
@dataclass
class Person:
    address: typing.Annotated[str, hug.Email()]
    note: typing.Annotated[str, hug.NonEmpty(), hug.TextArea()] | None
    _internal: str = "private-canary"
@dataclass
class Order:
    customer: Person
def quote(order: Order) -> int: return 12
"""
        before = self.export("before.json", source)
        self.assertEqual(
            [f["validation"] for f in before["fields"]], ["email", "nonempty"]
        )
        self.export(
            "after.json",
            source.replace("typing.Annotated[str, hug.Email()]", "str").replace(
                "hug.NonEmpty(), ", ""
            ),
        )
        self.assertEqual(
            [
                c["field"]
                for c in self.compare()
                if c["kind"] == "validation" and c["review"]
            ],
            ["order.customer.address", "order.customer.note"],
        )

    def test_missing_validation_is_unknown_and_malformed_evidence_is_refused(self):
        old = self.export("current.json", "def quote(name: str) -> str: return name\n")
        self.assertEqual(self.compare("current.json", "current.json", status=0), [])
        (field,) = old["fields"]
        del field["validation"]
        path = self.root / "old.json"
        path.write_text(json.dumps(old), encoding="utf-8")
        for first, second in (
            ("old.json", "old.json"),
            ("old.json", "current.json"),
            ("current.json", "old.json"),
        ):
            self.assertEqual(self.compare(first, second)[0]["kind"], "unknown")
        for rule in (None, "email", "private-canary", ["nonempty"]):
            field["validation"] = rule
            path.write_text(json.dumps(old), encoding="utf-8")
            self.command("diff", "old.json", "current.json", status=2)

    def test_validation_changes_when_the_replacement_is_not_plain_text(self):
        source = """import hug
from typing import Annotated, Literal
def quote(value: TYPE) -> int: return 1
"""
        for replacement in ("int", "list[str]", "Literal['A','B']"):
            self.export("after.json", source.replace("TYPE", replacement))
            for rule in ("Email", "NonEmpty"):
                with self.subTest(replacement=replacement, rule=rule):
                    self.export(
                        "before.json",
                        source.replace("TYPE", f"Annotated[str, hug.{rule}()]"),
                    )
                    for changes in (
                        self.compare(),
                        self.compare("after.json", "before.json"),
                    ):
                        self.assertIn(
                            "validation", [c["kind"] for c in changes if c["review"]]
                        )
            self.export("before.json", source.replace("TYPE", "str"))
            self.assertNotIn("validation", [c["kind"] for c in self.compare(status=0)])

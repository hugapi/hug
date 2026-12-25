"""Compare saved registrations offline and verify public fields against HTTP."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, server

APP = """
from dataclasses import dataclass
from pathlib import Path
import hug

@dataclass
class Person:
    name: str
    _email: str

@dataclass
class User(Person):
    pass

@hug.get("/users")
@hug.get("/directory", include=["name"])
@hug.get("/empty", include=[])
def users() -> list[User]:
    Path("called").touch()
    return [User("Ada", "contact@example.org")]
"""


class RuntimeDiffTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.script = self.root / "app.py"
        self.binary = Path(os.environ.get("HUG_BIN", HUG)).resolve()

    def export(self, source):
        self.script.write_text(source)
        result = subprocess.run(
            [HUG, "inspect", "--runtime", "app.py", "--json"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertNotIn("_email", result.stdout)
        self.assertNotIn("contact@example.org", result.stdout)
        self.assertFalse((self.root / "called").exists())
        return json.loads(result.stdout)

    def compare(self, before, after, *, status=0, text=False, strict=True):
        for filename, value in [("before.json", before), ("after.json", after)]:
            (self.root / filename).write_text(json.dumps(value))
        self.script.write_text('open("imported","w").close()')
        args = [self.binary, "diff", "before.json", "after.json"]
        if strict:
            args.append("--strict")
        if not text:
            args.append("--json")
        result = subprocess.run(
            args,
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=str(self.root / "absent"), PATH=""),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertFalse((self.root / "imported").exists())
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("private-marker", result.stdout + result.stderr)
        if status == 2:
            self.assertTrue(result.stderr)
            self.assertFalse(result.stdout)
            return result.stderr
        self.assertFalse(result.stderr)
        if text:
            return result.stdout
        report = json.loads(result.stdout)
        self.assertEqual(report["evidence"], "runtime")
        return report

    def test_declared_subclass_expansion_agrees_with_projected_bytes(self):
        old = self.export(APP)
        new = self.export(
            APP.replace("    _email: str", "").replace("    pass", "    email: str")
        )
        with server(self.root, "app.py", dev=True) as host:
            for path, record in [
                ("/users", {"name": "Ada", "email": "contact@example.org"}),
                ("/directory", {"name": "Ada"}),
                ("/empty", {}),
            ]:
                status, body = api_request(host, path)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body), [record])

        report = self.compare(old, new, status=1)
        self.assertEqual(report, self.compare(old, new, strict=False))
        (change,) = report["changes"]
        self.assertEqual(change["binding"], {"kind": "get", "name": "/users"})
        self.assertEqual((change["kind"], change["field"]), ("output_added", "email"))
        self.assertIn("GET /users email", self.compare(old, new, status=1, text=True))
        (removed,) = self.compare(new, old)["changes"]
        self.assertEqual(removed["kind"], "output_removed")

    def test_order_line_moves_and_method_identity(self):
        old = self.export(APP)
        moved = self.export("\n\n" + APP)
        moved["bindings"].reverse()
        self.assertEqual(self.compare(old, moved)["changes"], [])
        moved["bindings"][0]["kind"] = "post"
        report = self.compare(old, moved, status=1)
        self.assertEqual(
            [change["kind"] for change in report["changes"]],
            ["binding_removed", "binding_added"],
        )

    def test_providers_and_unknowns(self):
        source = """
import hug

@hug.get("/report", provide={"_actor": lambda request: "reader"})
def report(*, _actor) -> str:
    return "ok"
"""
        before = self.export(source)
        output = self.compare(before, before, text=True)
        self.assertIn("do not establish equivalent protection", output)
        after = self.export(
            source.replace(
                ', provide={"_actor": lambda request: "reader"}', ""
            ).replace("*, _actor", "")
        )
        (change,) = self.compare(before, after, status=1)["changes"]
        self.assertEqual(change["kind"], "providers_removed")
        for old, new in [(None, []), ([], None), (None, None)]:
            with self.subTest(old=old, new=new):
                base = after["bindings"][0]
                report = self.compare(
                    after | {"bindings": [base | {"output": old}]},
                    after | {"bindings": [base | {"output": new}]},
                    status=1,
                )
                self.assertEqual([c["kind"] for c in report["changes"]], ["unknown"])

    def test_input_changes_and_redaction(self):
        source = """
import hug
from typing import Literal

@hug.cli()
def ship(speed: Literal["slow", "express"] = "slow") -> int:
    return 1
"""
        before = self.export(source)
        after = self.export(source.replace('= "slow"', '= "express"'))
        (change,) = self.compare(before, after)["changes"]
        self.assertEqual(change["kind"], "default")
        revised = self.export(
            source.replace("slow", "fast").replace("ship(", "ship(weight: float, ")
        )
        changes = self.compare(before, revised, status=1)["changes"]
        self.assertEqual(
            {c["kind"] for c in changes},
            {"choices_removed", "choices_added", "input_added", "default"},
        )
        field = after["bindings"][0]["inputs"][0]
        field.update(default=None, choices=None)
        before["bindings"][0]["inputs"][0]["default"] = "private-marker"
        self.assertIn("redacted", self.compare(before, after, status=1, text=True))

    def test_scalar_list_and_nested_output_changes(self):
        source = """
import hug
from dataclasses import dataclass

@dataclass
class Person:
    name: str

@dataclass
class Record:
    owner: Person

@hug.get("/records")
def records() -> Record:
    raise AssertionError
"""
        before = self.export(source)
        after = self.export(
            source.replace("name: str", "name: str\n    email: str").replace(
                "-> Record", "-> list[Record] | None"
            )
        )
        changes = self.compare(before, after, status=1)["changes"]
        self.assertEqual(
            [(c["kind"], c["field"]) for c in changes],
            [("output_kind", None), ("output_added", "owner.email")],
        )
        scalar = self.export(source.replace("-> Record", "-> float"))
        integer = self.export(source.replace("-> Record", "-> int"))
        (change,) = self.compare(scalar, integer, status=1)["changes"]
        self.assertEqual(change["kind"], "output_kind")
        del integer["bindings"][0]["output_kind"]
        (change,) = self.compare(scalar, integer, status=1)["changes"]
        self.assertEqual(change["kind"], "unknown")

    def test_input_order_and_requiredness_without_exposing_values(self):
        source = """
import hug

@hug.post("/calculate")
def calculate(amount: int, count: int, legacy: bool) -> int:
    return amount * count
"""
        before = self.export(source)
        after = self.export(
            source.replace(
                "amount: int, count: int, legacy: bool",
                "count: int, amount: float = 1.0",
            )
        )
        changes = self.compare(before, after, status=1)["changes"]
        self.assertEqual(
            {c["kind"] for c in changes}, {"input_removed", "type", "order", "required"}
        )

    def test_malformed_and_mixed_evidence_fail_without_echoing_data(self):
        snapshot = self.export(APP)
        item = snapshot["bindings"][0]
        for update in [
            {"version": 3},
            {"evidence": "source"},
            {"bindings": [item, item]},
            {"bindings": [item | {"name": "/private-marker\x1b[2J"}]},
            {"bindings": [item | {"name": "/private-marker\u202e"}]},
            {"bindings": [item | {"output": ["a._private-marker"]}]},
            {"bindings": [item | {"output": ["a", "a"]}]},
            {"bindings": [item | {"providers": -1}]},
            {"bindings": [{k: v for k, v in item.items() if k != "output"}]},
        ]:
            with self.subTest(update=update):
                self.compare(snapshot, snapshot | update, status=2)

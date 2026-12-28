"""Installed before/after reviews must never execute an application or its cases."""

import json
import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HUG = Path(sysconfig.get_path("scripts")) / (
    "hug.exe" if sys.platform == "win32" else "hug"
)
GUARD = 'from pathlib import Path\nPath("imported").touch()\n'


class ApplicationReview(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "app.py"
        self.before = self.root / "before.json"

    def cli(self, *args, status=0):
        result = subprocess.run(
            [HUG, "review", *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertFalse((self.root / "imported").exists())
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr if status else result.stdout

    def save(self, target):
        self.before.write_text(self.cli(target, "--json"), encoding="utf-8")

    def changes(self, target):
        report = json.loads(self.cli(target, "--against", self.before, "--json"))
        return report["comparison"]["changes"]

    def test_stub_only_edit_and_line_move(self):
        self.app.write_text(GUARD + "def total(cost): return cost\n")
        stub = self.app.with_suffix(".pyi")
        stub.write_text("def total(cost: int) -> int: ...\n")
        self.save("total")
        self.app.write_text("\n" + self.app.read_text())
        self.assertFalse(
            [c for c in self.changes("total") if c["evidence"] != "unknown"]
        )
        stub.write_text("def total(cost: bool) -> bool: ...\n")
        changes = {c["kind"]: c for c in self.changes("total")}
        self.assertIn("app.pyi (line 1)", changes["stub"]["message"])
        projection = changes["interfaces"]
        self.assertEqual(projection["line"], 4)
        self.assertEqual(projection["evidence"], "projection")
        self.assertIn("number", projection["message"])
        self.assertIn("select", projection["message"])

    def test_registration_storage_layout_and_result(self):
        source = (
            GUARD
            + """
from dataclasses import dataclass
import hug
@dataclass
class Receipt:
    total: int

hug.site(navigation=[("Home", "/")])
db = hug.store.sqlite("never.db")
rows = db.collection("receipts", Receipt)

@hug.get("/receipt", provide={"_actor": _member}, include=["total"])
def read(*, _actor) -> Receipt: pass

@hug.page("/")
def home():
    return hug.text("First layout")
"""
        )
        self.app.write_text(source)
        self.app.with_suffix(".pyi").write_text(
            "def read(*, _actor: Secret) -> Receipt: ...\n"
        )
        self.save("app.py")
        self.app.write_text(
            source.replace("total: int", "total: int\n    note: str")
            .replace("_member", "_admin")
            .replace("/receipt", "/bill")
            .replace('["total"]', '["total", "note"]')
            .replace("First", "Second")
            .replace("Home", "Index")
        )
        changes = {c["kind"]: c for c in self.changes("app.py")}
        self.assertTrue(
            {
                "registrations",
                "providers",
                "selection",
                "page",
                "site",
                "output_added",
                "unknown",
            }
            <= changes.keys(),
            changes,
        )
        self.assertEqual(changes["storage"]["field"], "Receipt.note")
        lines = self.app.read_text().splitlines()
        self.assertIn("note: str", lines[changes["storage"]["line"] - 1])
        for key in ("registrations", "providers", "selection"):
            self.assertIn("@hug.get", lines[changes[key]["line"] - 1])
        self.assertFalse((self.root / "never.db").exists())
        for text in (
            self.before.read_text(),
            self.cli("app.py", "--against", self.before),
        ):
            for private in (
                "_member",
                "_admin",
                "_actor",
                "never.db",
                "First layout",
                "/receipt",
            ):
                self.assertNotIn(private, text)
            self.assertIn("authorization", text)

    def test_project_membership_validation_and_stale_example(self):
        source = (
            GUARD
            + '''
from typing import Annotated
import hug

def quote(weight: Annotated[int, hug.Range(ge=1)]) -> int:
    """
    >>> quote(400001)
    987654321
    """
    Path("imported").touch()
    return weight
'''
        )
        self.app.write_text(source)
        extra = self.root / "other.py"
        extra.write_text("def old(): pass\n")
        self.save(".")
        self.assertNotIn("987654321", self.before.read_text())
        self.app.write_text(source.replace("ge=1)]", "ge=2)], *, rush: bool"))
        extra.write_text("def new(): pass\n")
        changes = {c["kind"]: c for c in self.changes(".")}
        self.assertEqual(changes["function_added"]["target"], "other.py:new")
        self.assertEqual(changes["function_removed"]["target"], "other.py:old")
        self.assertIn("bounds", changes)
        self.assertIn("examples", changes)
        self.assertIn("--rush", changes["interfaces"]["message"])
        self.assertIn("Example at line", self.cli(".", "--against", self.before))

    def test_malformed_wrong_or_duplicate_baseline(self):
        self.app.write_text(GUARD + "def total(n: int) -> int: return n\n")
        self.save("app.py")
        self.assertIn(
            "same target", self.cli("total", "--against", self.before, status=2)
        )
        report = json.loads(self.before.read_text())
        report["items"] *= 2
        for data in (report, [], {"version": 2}, None):
            self.before.write_text(json.dumps(data))
            self.assertIn(
                "error", self.cli("app.py", "--against", self.before, status=2)
            )

    def test_example_values_and_provider_edits_without_a_signature_change(self):
        source = (
            GUARD
            + '''
import hug
@hug.post("/pay", provide={"_actor": _member})
def pay(n: int, *, _actor) -> int: return n

def total(n: int) -> int:
    """
    >>> total(42)
    123456789
    """
    return n
'''
        )
        self.app.write_text(source)
        self.save("./app.py")
        baseline = json.loads(self.before.read_text())
        self.assertEqual(list(baseline["modules"]), ["app.py"])
        self.app.write_text(source.replace("_member", "_admin"))
        changes = self.changes("./app.py")
        self.assertEqual(
            [c["kind"] for c in changes if c["evidence"] != "unknown"], ["providers"]
        )
        self.app.write_text(source.replace("123456789", "234567890"))
        self.assertIn("examples", {c["kind"] for c in self.changes("./app.py")})
        self.assertNotIn("123456789", self.before.read_text())

    def test_presentation_only_and_unchanged_source(self):
        self.app.write_text(GUARD + "def total(n: int) -> int: return n\n")
        self.save("total")
        self.assertEqual(self.changes("total"), [])
        (self.root / "app.hug.toml").write_text('[total]\nbutton = "Compute cost"\n')
        (change,) = self.changes("total")
        self.assertEqual(change["kind"], "presentation")
        self.assertIn("app.hug.toml [total]", change["message"])
        self.assertIn("button", change["message"])
        self.assertNotIn("Compute cost", self.cli("total", "--against", self.before))

    def test_stale_presentation_keeps_the_source_diff(self):
        self.app.write_text(GUARD + "def total(n: int) -> int: return n\n")
        (self.root / "app.hug.toml").write_text('[total.fields.n]\nlabel = "Count"\n')
        self.save("app.py")
        self.app.write_text(GUARD + "def total(count: int) -> int: return count\n")
        changes = {c["kind"]: c for c in self.changes("app.py")}
        self.assertEqual(changes["presentation"]["evidence"], "unknown")
        self.assertEqual(changes["removed"]["field"], "n")
        self.assertIn(
            "unknown public field", self.cli("app.py", "--against", self.before)
        )

    def test_wrapper_and_source_export_review_never_runs_or_copies_inputs(self):
        self.app.write_text(GUARD + "from math import sqrt\nvalue = sqrt(1234567)\n")
        self.save("app.py")
        self.assertNotIn("1234567", self.before.read_text())
        self.app.write_text(GUARD + "from math import ceil\nvalue = ceil(1.2)\n")
        kinds = {entry["kind"] for entry in self.changes("app.py")}
        self.assertTrue({"library_import", "operations"} <= kinds)
        self.app.write_text(
            GUARD
            + "def transform(n: int):\n    from math import sqrt\n    return sqrt(n)\n"
        )
        self.save("transform")
        self.app.write_text(
            self.app.read_text().replace("return sqrt(n)", "return str(sqrt(n))")
        )
        changes = self.changes("transform")
        self.assertIn("conversion", {entry["kind"] for entry in changes})
        self.assertTrue(all(entry["target"] == "app.py:transform" for entry in changes))

    def test_compare_same_library_selection_only(self):
        self.save("math.sqrt")
        self.assertEqual(self.changes("math.sqrt"), [])
        report = json.loads(self.before.read_text())
        report["items"][0]["origin"] = "another installation"
        self.before.write_text(json.dumps(report))
        self.assertEqual(self.changes("math.sqrt")[0]["kind"], "origin")
        self.assertIn(
            "Library origin changed", self.cli("math.sqrt", "--against", self.before)
        )
        self.assertIn(
            "same target", self.cli("math.sin", "--against", self.before, status=2)
        )

    def test_method_and_constructor_stub_changes_and_missing_selection(self):
        stub = self.root / "shippingkit.pyi"
        (self.root / "shippingkit.py").write_text(GUARD)
        source = (
            "class Parcel:\n"
            "    def __init__(self, weight: int = 34567891): ...\n"
            "    def quote(self, distance: int) -> float: ...\n"
        )
        stub.write_text(source)
        with patch.dict(os.environ, HUG_STUB_PATH=str(self.root)):
            for target, line in (
                ("shippingkit.Parcel", 2),
                ("shippingkit.Parcel.quote", 3),
            ):
                self.save(target)
                self.assertNotIn("34567891", self.before.read_text())
                stub.write_text(source.replace("int", "float"))
                change = next(
                    c for c in self.changes(target) if c["kind"] == "declarations"
                )
                self.assertEqual(change["line"], line)
                self.assertIn(
                    f"line {line}", self.cli(target, "--against", self.before)
                )
                stub.write_text(source)
            stub.write_text(source.replace("quote", "estimate"))
            self.assertEqual(self.changes(target)[0]["evidence"], "unknown")
            self.assertIn("Cannot resolve", self.cli(target, "--against", self.before))

    def test_saved_workflow_links_only_consumers_and_survives_line_moves(self):
        source = GUARD + (
            "from decimal import Decimal as D\n"
            'amount = D("7654321.09")\n'
            'rounded = amount.quantize(D("0.1"))\n'
            "alias = rounded\n"
            "print(str(alias))\n"
            "print(D(99))\n"
        )
        self.app.write_text(source)
        self.save("app.py")
        self.app.write_text("\n" + source)
        self.assertEqual(self.changes("app.py"), [])
        self.app.write_text(source.replace("7654321.09", "1234567.89"))
        changes = self.changes("app.py")
        self.assertEqual(
            [(c["line"], c["kind"]) for c in changes],
            [(4, "operations"), (5, "dependent"), (6, "dependent"), (7, "dependent")],
        )
        self.assertIn("decimal.Decimal", changes[0]["message"])
        self.assertIn("quantize", changes[1]["message"])
        self.assertTrue(all(c["evidence"] == "projection" for c in changes[1:]))
        for text in (
            self.before.read_text(),
            self.cli("app.py", "--against", self.before),
        ):
            self.assertNotIn("7654321", text)
            self.assertNotIn("1234567", text)
        self.app.write_text(source.replace("alias = rounded\n", ""))
        removed, affected = self.changes("app.py")
        self.assertIn("baseline", removed["message"])
        self.assertEqual((affected["kind"], affected["line"]), ("dependent", 6))

    def test_project_callers_for_call_free_result_conversion(self):
        self.app.write_text(GUARD + "def total(n: int): return n\n")
        (self.root / "orders.py").write_text(
            "from app import total as cost\n"
            "def quote(n: int): return cost(n)\n"
            "def report(n: int): return str(quote(n))\n"
            "def unrelated(n: int): return n\n"
        )
        self.save(".")
        self.app.write_text(self.app.read_text().replace("return n", "return [n]"))
        changes = self.changes(".")
        self.assertEqual(
            [
                (c["target"], c["kind"], c["line"])
                for c in changes
                if c["evidence"] != "unknown"
            ],
            [
                ("app.py:total", "conversion", 3),
                ("orders.py:quote", "caller", 2),
                ("orders.py:report", "caller", 3),
            ],
        )

    def test_generated_adapter_receiver_and_result_projection(self):
        wrapper = subprocess.run(
            [HUG, "adapt", "textwrap.TextWrapper.wrap", "--construct", "--preview"],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        ).stdout
        source = GUARD + wrapper
        self.app.write_text(source)
        self.save("app.py")
        self.app.write_text(
            source.replace("_receiver = _call(", "_receiver = _call(87654321,")
        )
        changes = [
            c
            for c in self.changes("app.py")
            if c["kind"] in {"operations", "dependent"}
        ]
        self.assertIn("textwrap.TextWrapper", changes[0]["message"])
        self.assertIn(".wrap", changes[1]["message"])
        self.assertNotIn("87654321", self.cli("app.py", "--against", self.before))
        self.app.write_text(
            source.replace(
                "return _receiver.wrap(text)", "return str(_receiver.wrap(text))"
            )
        )
        conversion = next(
            c for c in self.changes("app.py") if c["kind"] == "conversion"
        )
        self.assertIn("str", conversion["message"])
        self.assertIn(
            "return str", self.app.read_text().splitlines()[conversion["line"] - 1]
        )

    def test_collection_export_change_is_not_a_runtime_exposure_claim(self):
        tools = self.root / "tools.py"
        source = (
            GUARD + '__all__ = ["quote"]\n'
            "def quote(n: int) -> int: return n\n"
            "def bill(n: int) -> int: return n\n"
        )
        tools.write_text(source)
        self.save("tools.py")
        tools.write_text(source.replace('["quote"]', '["quote", "bill"]'))
        changes = {c["kind"]: c for c in self.changes("tools.py")}
        self.assertEqual(changes["exports"]["line"], 3)
        self.assertIn("MCP tool selection", changes["exports"]["message"])
        self.assertEqual(changes["function_added"]["target"], "tools.py:bill")
        self.assertIn(
            "Test access separately", self.cli("tools.py", "--against", self.before)
        )

    def test_removing_a_replay_stop_never_runs_the_next_operation(self):
        source = (
            "from pathlib import Path\n"
            'output = Path("private-output.txt")\n'
            "import builtins as _builtins\n"
            'raise _builtins.SystemExit("Stopped before output.write_text")\n'
            'output.write_text("private-input")\n'
        )
        self.app.write_text(source)
        self.save("app.py")
        self.app.write_text(source.replace("raise ", "# raise "))
        (change,) = self.changes("app.py")
        self.assertEqual((change["kind"], change["line"]), ("replay_stop", 4))
        self.assertIn("may now run", change["message"])
        self.assertNotIn("private-", self.before.read_text())
        self.assertFalse((self.root / "private-output.txt").exists())

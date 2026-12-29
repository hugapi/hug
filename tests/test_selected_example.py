"""Select one reviewed scalar assertion on the actual trusted module."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_runtime import HUG

SOURCE = '''
import os
from pathlib import Path
import hug

Path("imported").touch()
print("CANARY import")
class Unavailable(ValueError): pass

@hug.example(weight=10, international=True).named("Overseas").returns(45)
@hug.example(weight=-1).named("Negative").raises(Unavailable)
@hug.example(weight=12).named("Preview")
def quote(weight: float, international: bool = False):
    """Calculate shipping.

    >>> quote(2)
    2.5
    """
    with Path("calls").open("a") as log:
        print(weight, international, file=log)
    os.write(2, b"CANARY diagnostic")
    if weight < 0:
        raise Unavailable("CANARY exception")
    return weight * (4.5 if international else 1.25)
'''


class SelectOneExample(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / "parcel.py"
        self.file.write_text(SOURCE, encoding="utf-8")
        self.calls = self.root / "calls"
        self.imported = self.root / "imported"

    def companion(self, value=0, *, key="weight", label="Free", expected=0):
        case = {
            "id": "zero",
            "name": label,
            "inputs": {key: value},
            "expectation": {"kind": "returns", "value": expected},
        }
        (self.root / "parcel.quote.examples.json").write_text(
            json.dumps({"version": 1, "cases": [case]})
        )

    def invoke(self, *args, status=0):
        result = subprocess.run(
            [HUG, "test", "parcel.py:quote", "--example", *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=10,
        )
        report = result.stdout + result.stderr
        self.assertNotIn("CANARY", report)
        self.assertEqual(result.returncode, status, result)
        if status < 2:
            self.assertIn("PASS" if not status else "FAIL", report)

        return report

    def test_adjacent_float_replays_decorator_id_and_named_companion(self):
        source = SOURCE.replace(
            "weight: float, international: bool", "weight, international"
        )
        self.file.write_text(source)
        line = next(i for i, s in enumerate(source.splitlines(), 1) if "Overseas" in s)
        self.companion(10, label="Export", expected=12.5)
        for alias, kind in (
            ("", "float"),
            ("Mass = float\n", "Mass"),
            ("from typing import TypeAlias\nMass: TypeAlias = float\n", "Mass"),
        ):
            with self.subTest(alias=alias):
                self.file.with_suffix(".pyi").write_text(
                    f"{alias}def quote(weight: {kind}, international: bool = ...) -> float: ..."
                )
                self.calls.unlink(missing_ok=True)
                self.invoke(f"decorator:{line}")
                self.invoke("Export")
                self.assertEqual(
                    self.calls.read_text().splitlines(), ["10 True", "10 False"]
                )

    def test_required_adjacent_numbers_and_flags_replay_exact_inputs(self):
        for params, hints, inputs, expected in (
            ("weight", "weight: int", "weight=0", "(0,)"),
            ("rush", "rush: bool", "rush=False", "(False,)"),
            (
                "weight, count, rush",
                "weight: float, count: int, rush: bool",
                "weight=2.5, count=2, rush=True",
                "(2.5, 2, True)",
            ),
        ):
            with self.subTest(hints=hints):
                self.file.write_text(
                    "from pathlib import Path\nimport hug\n"
                    f'@hug.example({inputs}).named("Order").returns(1)\n'
                    f"def quote({params}):\n"
                    f'    Path("calls").write_text(repr(({params},)))\n'
                    "    return 1\n"
                )
                self.file.with_suffix(".pyi").write_text(f"def quote({hints}): ...")
                self.invoke("Order")
                self.assertEqual(self.calls.read_text(), expected)

    def test_optional_float_rechecks_widening_and_live_defaults(self):
        source = (
            'from pathlib import Path\nPath("imported").touch()\nimport hug\n'
            '@hug.example().named("Default").returns(2)\n'
            'def quote(weight=2):\n    Path("calls").write_text(repr(weight))\n'
            "    return weight\n"
        )
        self.file.write_text(source)
        stub = self.file.with_suffix(".pyi")
        valid = "def quote(weight: float = ...): ..."
        self.companion(2.5, expected=2.5)
        stub.write_text(valid)
        with patch.dict(os.environ, HUG_STUB_PATH=str(self.root)):
            self.invoke("zero", status=2)
        self.assertFalse(self.imported.exists())
        self.invoke("zero")
        self.assertEqual(self.calls.read_text(), "2.5")
        self.invoke("Default")
        self.assertEqual(self.calls.read_text(), "2")
        self.calls.unlink()
        self.imported.unlink()
        for stale in (
            valid.replace("weight", "mass"),
            valid.replace(" = ...", ""),
            valid.replace("float", "int"),
            valid + "\n" + valid,
        ):
            with self.subTest(stale=stale):
                stub.write_text(stale)
                self.invoke("zero", status=2)
                self.assertFalse(self.imported.exists())
        stub.write_text(valid)
        self.file.write_text(source + "quote.__defaults__ = None\n")
        self.invoke("zero", status=2)
        self.assertTrue(self.imported.exists())
        self.assertFalse(self.calls.exists())

    def test_invalid_required_adjacent_inputs_never_import(self):
        self.file.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            'def quote(weight):\n    Path("calls").touch()\n    return weight\n'
        )
        for kind, value in (
            ("int", True),
            ("int", 2.5),
            ("bool", 1),
            ("str", "plain"),
            ("float | None", 2.5),
        ):
            with self.subTest(kind=kind, value=value):
                self.file.with_suffix(".pyi").write_text(
                    f"def quote(weight: {kind}): ..."
                )
                self.companion(value, expected=value)
                self.invoke("zero", status=2)
                self.assertFalse(self.imported.exists())
                self.assertFalse(self.calls.exists())

    def test_invalid_adjacent_float_replay_never_imports(self):
        source = SOURCE.replace(
            "weight: float, international: bool", "weight, international"
        )
        stub = "def quote(weight: float, international: bool = ...) -> float: ..."
        for declaration, program in (
            (stub.replace("weight", "mass"), source),
            (stub.replace("bool", "int"), source),
            (stub + "\n" + stub.replace("float", "str"), source),
            ("float = str\n" + stub, source),
            (stub, source.replace("weight=10", "weight='wrong'")),
            (stub, source.replace("def quote", '@hug.get("/rates")\ndef quote')),
        ):
            with self.subTest(declaration=declaration, program=program):
                self.file.write_text(program)
                self.file.with_suffix(".pyi").write_text(declaration)
                self.invoke("Overseas", status=2)
                self.assertFalse(self.imported.exists())
                self.assertFalse(self.calls.exists())

    def test_adjacent_float_companion_requires_review_before_import(self):
        self.file.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            'def quote(weight):\n    Path("calls").touch()\n    return weight * 1.25\n'
        )
        self.file.with_suffix(".pyi").write_text(
            "def quote(weight: float) -> float: ..."
        )
        self.companion("10", expected=12.5)
        self.invoke("zero", status=2)
        self.companion(10, expected=12.5)
        self.invoke("unknown", status=2)
        with patch.dict(os.environ, HUG_STUB_PATH=str(self.root)):
            self.invoke("zero", status=2)
        self.assertFalse(self.imported.exists())
        self.assertFalse(self.calls.exists())
        self.invoke("zero")
        self.assertTrue(self.calls.exists())
        self.companion(10, expected=99)
        self.invoke("zero", status=1)

    def choice_case(self):
        self.file.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            'def quote(label):\n    Path("calls").touch()\n    return label.upper()\n'
        )
        stub = self.file.with_suffix(".pyi")
        stub.write_text(
            'from typing import Literal\ndef quote(label: Literal["café", "example"]) -> str: ...\n',
            encoding="utf-8",
        )
        self.companion("café", key="label", label="Cafe", expected="CAFÉ")
        return stub

    def test_adjacent_choices_replay_requires_independent_expectation(self):
        self.choice_case()
        self.invoke("Cafe")
        self.assertTrue(self.calls.exists())
        self.companion("example", key="label", expected="CANARY")
        self.invoke("zero", status=1)
        self.imported.unlink()
        companion = self.root / "parcel.quote.examples.json"
        data = json.loads(companion.read_text())
        data["cases"][0]["expectation"] = {"kind": "input"}
        companion.write_text(json.dumps(data))
        self.assertIn("Input-only", self.invoke("zero", status=2))
        self.assertFalse(self.imported.exists())

    def test_choice_and_stub_failures_precede_import(self):
        stub = self.choice_case()
        original = stub.read_text(encoding="utf-8")
        for invalid in ("CANARY", 1, None):
            self.companion(invalid, key="label")
            self.assertIn("Literal", self.invoke("zero", status=2))
        self.choice_case()
        for declaration in (
            original.replace("label:", "other:"),
            original.replace("label:", "*, label:"),
            original + original,
            "def quote(label: str): ...",
        ):
            stub.write_text(declaration, encoding="utf-8")
            self.invoke("Cafe", status=2)
        self.assertFalse(self.imported.exists())

    def test_changed_runtime_choices_cannot_call_handler(self):
        self.choice_case()
        override = self.root / "override"
        override.mkdir()
        (override / "parcel.pyi").write_text(
            'from typing import Literal\ndef quote(label: Literal["example"]): ...'
        )
        with patch.dict(os.environ, HUG_STUB_PATH=str(override)):
            self.invoke("Cafe", status=2)
        self.assertFalse(self.calls.exists())

    def test_selects_only_one_by_exact_name_or_id(self):
        self.companion()
        line = next(i for i, s in enumerate(SOURCE.splitlines(), 1) if ">>> quote" in s)
        for label, row in (
            ("Overseas", "10 True"),
            ("Negative", "-1 False"),
            (f"doctest:{line}", "2 False"),
            ("zero", "0 False"),
            ("Free", "0 False"),
        ):
            with self.subTest(label=label):
                self.calls.unlink(missing_ok=True)
                self.invoke(label)
                self.assertEqual(self.calls.read_text().splitlines(), [row])

    def test_positional_doctest_replays_in_signature_order_and_keeps_defaults(self):
        source = '''from pathlib import Path

def quote(weight: int, base: int = 2, /, *, rush: bool = False):
    """Price a shipment.

    >>> quote(10)
    20
    >>> quote(10, 3, rush=True)
    31
    """
    print("CANARY")
    with Path("calls").open("a") as log:
        print(weight, base, rush, file=log)
    return weight * base + rush
'''
        self.file.write_text(source)
        self.invoke("doctest:6")
        self.invoke("doctest:8")
        self.file.write_text(source.replace("+ rush", "+ rush + 1"))
        self.invoke("doctest:8", status=1)
        self.file.write_text(source + "quote.__defaults__ = None\n")
        self.invoke("doctest:6", status=2)
        self.assertEqual(
            self.calls.read_text().splitlines(),
            ["10 2 False", "10 3 True", "10 3 True"],
        )

    def test_typed_mismatch_async_and_unexpected_exception_are_redacted(self):
        self.file.write_text(SOURCE.replace("def quote", "async def quote"))
        self.invoke("Overseas")
        self.companion(expected=False)
        self.invoke("zero", status=1)
        self.companion(expected="CANARY assertion")
        self.invoke("zero", status=1)
        self.companion(-5)
        self.invoke("zero", status=1)
        self.assertEqual(len(self.calls.read_text().splitlines()), 4)

    def test_input_only_unknown_mixed_and_ambiguous_selectors_never_import(self):
        for args in [
            (),
            ("CANARY",),
            ("overseas",),
            ("Preview",),
            ("Overseas", "--interfaces"),
        ]:
            self.invoke(*args, status=2)
        self.companion(label="Overseas")
        self.invoke("Overseas", status=2)
        self.companion(key="mass")
        self.invoke("zero", status=2)
        self.assertFalse(self.imported.exists())

    def test_registration_and_sensitive_inputs_are_refused(self):
        for decl in (
            SOURCE.replace("def quote", '@hug.get("/rates")\ndef quote'),
            SOURCE.replace("weight: float", "weight: float, _actor"),
            SOURCE.replace("weight: float", "weight: float, password: str"),
        ):
            self.file.write_text(decl)
            self.invoke("Overseas", status=2)
            self.assertFalse(self.imported.exists())

    def test_rechecks_dynamic_registration_on_import_and_refuses_to_run(self):
        self.file.write_text(SOURCE + '\ngetattr(hug, "get")("/rates")(quote)\n')
        self.invoke("Overseas", status=2)
        self.assertTrue(self.imported.exists())
        self.assertFalse(self.calls.exists())

    def test_import_failures_and_early_exit_cannot_pass(self):
        for statement in [
            'raise RuntimeError("CANARY")',
            "raise SystemExit(0)",
            "raise SystemExit(80)",
            "os._exit(0)",
            'os.write(1, b"PASS"); os._exit(0)',
        ]:
            self.file.write_text(SOURCE + "\n" + statement)
            self.invoke("Overseas", status=2)
            self.assertFalse(self.calls.exists())

    def test_one_run_disclosure_distinguishes_mismatch_and_hidden_text(self):
        def result(*options, status=0):
            process = subprocess.run(
                [HUG, "test", "quote", "--example", "Overseas", *options],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                text=True,
                capture_output=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(process.returncode, status, process)
            self.assertNotIn("CANARY", process.stdout + process.stderr)
            if status == 2:
                self.assertFalse(process.stdout)
                return None
            self.assertFalse(process.stderr)
            receipt = json.loads(process.stdout)
            self.assertEqual(receipt["version"], 1)
            self.assertIs(receipt["passed"], status == 0)
            return receipt["observed"]

        result("--show-result", status=2)
        result("--json", "--json", status=2)
        self.assertFalse(self.imported.exists())
        self.assertEqual(result("--json"), {"kind": "withheld"})
        self.assertEqual(
            result("--show-result", "--json"), {"kind": "returns", "value": 45}
        )
        for outcome, expected in (
            ("return False", {"kind": "returns", "value": False}),
            ("return 0", {"kind": "returns", "value": 0}),
            ("return None", {"kind": "returns", "value": None}),
            ("return 'CANARY'", {"kind": "withheld"}),
            ("raise ValueError('CANARY')", {"kind": "raises", "value": "ValueError"}),
            ("raise Unavailable('CANARY')", {"kind": "withheld"}),
        ):
            self.file.write_text(
                SOURCE.replace(
                    "return weight * (4.5 if international else 1.25)", outcome
                )
            )
            observed = result("--json", "--show-result", status=1)
            self.assertEqual(observed, expected)
            if expected.get("kind") == "returns":
                self.assertIs(observed["value"], expected["value"])
        self.assertEqual(self.calls.read_text().splitlines(), ["10 True"] * 8)

"""Compare inspection, review and disposable adapters using identical source bytes."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_fixture_sessions import ALL, SEVEN
from test_runtime import HUG

QUOTE = """import hug
from pathlib import Path
Path("imported").touch()

@hug.example(weight=10, international=True).returns(45.0)
def quote(weight, international=False):
    return weight * (4.50 if international else 1.25)
"""
STUB = "def quote(weight: float, international: bool = ...) -> float: ..."


ALIASED = (
    "from builtins import float as Mass\n"
    "from typing import Optional as Maybe\n"
    + STUB.replace("float", "Mass").replace("bool", "Maybe[bool]")
)
DOMESTIC = (
    QUOTE.replace("True", "False")
    .replace("45.0", "12.5")
    .replace("=False):", "=True):")
)


class AdjacentConsistency(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.stub_path = ""
        self.source = self.root / "file.py"
        self.stub = self.root / "file.pyi"
        self.source.write_text(QUOTE)
        self.stub.write_text(STUB)

    def command(self, *args, status=0, machine=True):
        result = subprocess.run(
            [HUG, *args, *(["--json"] if machine else [])],
            cwd=self.root,
            check=False,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, HUG_STUB_PATH=self.stub_path
            ),
            capture_output=True,
            text=True,
            timeout=90,
        )
        self.assertEqual(result.returncode, status, result)
        self.stderr = result.stderr
        return json.loads(result.stdout) if machine else result.stdout

    def inspect(self):
        static = self.command("inspect", "file.py:quote", "--examples")
        review = self.command("inspect", "file.py:quote", "--types")["items"][0]
        self.assertEqual(
            [(f["type"], f["control"]) for f in static["fields"]],
            [(f["type"], f["control"]) for f in review["fields"]],
        )
        self.assertFalse((self.root / "imported").exists())
        return static, review

    def override_project(self):
        other = self.root / "other"
        other.mkdir()
        self.stub_path = str(other)
        # A disposable copy has a different working directory. Track imports
        # in the original project for both single and suite replay.
        marker = self.root / "imported"
        self.source.write_text(
            QUOTE.replace(".returns", '.named("Ship").returns').replace(
                'Path("imported")', f"Path({str(marker)!r})"
            )
        )
        return other

    def assert_stub_blocked(self):
        static = self.command("inspect", "file.py:quote", "--examples")
        self.assertIsNone(static["fields"][0]["type"])
        self.assertFalse(static["examples"]["cases"])
        self.command("check", "file.py", "--examples", "--strict", status=1)
        self.command("test", "quote", "--example", "Ship", machine=False, status=2)
        args = ("test", "quote", "--interfaces", "--examples", "python")
        for flags in (("--plan",), ()):
            report = self.command(*args, *flags, status=2)
            self.assertEqual(report["status"], "not_executed")
            self.assertEqual(report["checks"], [])
            self.assertIsNone(report["revision"])
        self.assertFalse((self.root / "imported").exists())

    def test_matching_override_never_becomes_adjacent_in_disposable_checks(self):
        other = self.override_project()
        for roots in ((".",), (self.root, self.root), (other, self.root)):
            with self.subTest(roots=roots):
                self.stub_path = os.pathsep.join(map(str, roots))
                self.assert_stub_blocked()
        self.command(
            "test",
            "quote",
            "--interfaces",
            "--examples",
            "python",
            machine=False,
            status=2,
        )
        self.assertIn("HUG_STUB_PATH", self.stderr)

    def test_conflicting_or_invalid_override_never_falls_back(self):
        other = self.override_project()
        candidate = other / "file.pyi"
        candidate.write_text(STUB.replace("weight: float", "weight: str"))
        review = self.command("inspect", "file.py:quote", "--types")["items"][0]
        self.assertEqual(review["fields"][0]["stub_type"], "str")
        self.assert_stub_blocked()
        candidate.write_text("def quote(")
        self.assert_stub_blocked()
        candidate.unlink()
        (other / "file").mkdir()
        (other / "file" / "__init__.pyi").write_text(STUB)
        self.assert_stub_blocked()
        self.stub.unlink()
        self.assert_stub_blocked()

    def test_override_alias_explains_unresolved_control_before_trusted_run(self):
        other = self.override_project()
        (other / "file.pyi").write_text(
            "Mass = float\n" + STUB.replace("float", "Mass")
        )
        _, review = self.inspect()
        weight = review["fields"][0]
        self.assertEqual(review["source"], "override")
        self.assertEqual(weight["stub_type"], "Mass")
        self.assertIsNone(weight["type_source"])
        self.assertIsNone(weight["control"])
        note = next(n for n in review["diagnostics"] if "HUG_STUB_PATH" in n)
        self.assertIn("weight", note)
        self.assertIn("trusted run", note)
        self.assertIn("disposable checks", note)
        self.assertIn(note, self.command("inspect", "quote", "--types", machine=False))
        self.assert_stub_blocked()
        result = self.command("run", "quote", "10.5", machine=False)
        self.assertEqual(result.strip(), "13.125")
        self.command("run", "quote", "oops", machine=False, status=2)
        self.assertIn("invalid_float", self.stderr)

    def test_differing_stub_annotation_keeps_inline_control(self):
        self.source.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def quote(weight: str): return type(weight).__name__\n"
        )
        for root in ("", str(self.root)):
            self.stub_path = root
            with self.subTest(root=root):
                self.stub.write_text("def quote(weight: float): ...")
                _, review = self.inspect()
                field = review["fields"][0]
                self.assertEqual(field["type_source"], "inline")
                self.assertEqual(field["control"], "text")
                self.assertIn(
                    "weight: inline annotation takes precedence",
                    str(review["diagnostics"]),
                )
                self.stub.write_text("def quote(weight: str): ...")
                self.assertEqual(self.inspect()[1]["diagnostics"], [])

    def test_uncertain_override_never_supplies_adjacent_evidence(self):
        other = self.override_project()
        candidate = other / "file.pyi"
        candidate.mkdir()
        self.assert_stub_blocked()
        candidate.rmdir()
        (self.root / "__init__.py").touch()
        self.assert_stub_blocked()

    def test_unrelated_override_keeps_adjacent_checks_and_python_literals(self):
        other = self.override_project()
        self.source.write_text(
            self.source.read_text().replace(
                "return weight",
                'Path("kind").write_text(type(weight).__name__)\n    return weight',
            )
        )
        (other / "case.pyi").write_text("def quote(")
        self.stub_path = os.pathsep.join(["", "other", "other", "missing"])
        static, _ = self.inspect()
        self.assertEqual(static["fields"][0]["type_source"], "adjacent")
        self.command("check", "file.py", "--examples", "--strict")
        args = ("test", "quote", "--interfaces", "--examples", "python")
        plan = self.command(*args, "--plan")
        self.assertFalse((self.root / "imported").exists())
        report = self.command(*args)
        self.assertEqual(report["revision"], plan["revision"])
        self.assertEqual(report["status"], "passed")
        (self.root / "imported").unlink()
        self.command("test", "quote", "--example", "Ship", machine=False)
        self.assertEqual((self.root / "kind").read_text(), "int")
        (self.root / "imported").unlink()
        self.stub.unlink()
        self.assert_stub_blocked()

    def test_inspection_lists_use_checked_stubs_without_importing(self):
        with self.source.open("a") as f:
            f.write("\ndef other(value): return value\n")
        for hint in (STUB, ALIASED, STUB.replace("weight", "mass"), STUB + "\n" + STUB):
            self.stub.write_text(hint)
            selected = self.command("inspect", "quote")
            for target in (".", "file.py"):
                with self.subTest(hint=hint, target=target):
                    quote, other = self.command("inspect", target)["functions"]
                    for key in (
                        "fields",
                        "examples",
                        "warnings",
                        "signature",
                        "return_type",
                    ):
                        self.assertEqual(quote.get(key), selected.get(key), key)
                    self.assertIsNone(other["fields"][0]["type"])
                    self.command("inspect", target, machine=False)
                    if hint in (STUB, ALIASED):
                        self.assertNotIn("Example at line", self.stderr)
                        self.assertEqual(quote["fields"][0]["type_source"], "adjacent")
                    else:
                        self.assertIsNone(quote["fields"][0]["type"])
        self.assertFalse((self.root / "imported").exists())

    def test_aliases_preserve_explicit_false_and_the_python_default(self):
        self.source.write_text(DOMESTIC)
        self.stub.write_text(ALIASED)
        static, review = self.inspect()
        self.assertEqual(review["diagnostics"], [])
        self.assertEqual(review["fields"][0]["stub_type"], "Mass")
        self.assertEqual(review["fields"][0]["type_source"], "adjacent")
        self.assertIn(
            "float from adjacent",
            self.command("inspect", "quote", "--types", machine=False),
        )
        self.assertEqual(static["return_type"], "float")
        weight, flag = static["fields"]
        self.assertEqual(weight["type"], "float")
        self.assertEqual(flag["control"], "nullable_checkbox")
        self.assertEqual(flag["default"], "True")
        self.assertEqual(flag["type_source"], "adjacent")
        form = self.command("inspect", "quote", "--form-examples")
        self.assertEqual(form["fields"], static["fields"])
        self.assertIs(form["form_examples"][0]["inputs"]["international"], False)
        self.command("check", "file.py", "--examples", "--strict")
        self.assertFalse((self.root / "imported").exists())
        run = ("run", "quote", "10")
        self.assertEqual(self.command(*run, machine=False).strip(), "45.0")
        self.assertEqual(
            self.command(*run, "--no-international", machine=False).strip(), "12.5"
        )

        self.assertNotIn("Runtime signature differs", self.stderr)

    def test_direct_and_qualified_aliases_share_the_same_description(self):
        self.source.write_text(DOMESTIC)
        for imports, weight, flag in (
            ("import builtins as b\nimport typing as t", "b.float", "t.Optional[bool]"),
            (
                "import builtins\nimport typing",
                "builtins.float",
                "typing.Optional[bool]",
            ),
            ("Mass = float", "Mass", "bool | None"),
            (
                "from typing import TypeAlias\nMass: TypeAlias = float",
                "Mass",
                "None | bool",
            ),
        ):
            with self.subTest(imports=imports):
                (self.root / "imported").unlink(missing_ok=True)
                self.stub.write_text(
                    imports + "\n" + STUB.replace("float", weight).replace("bool", flag)
                )
                static, review = self.inspect()
                self.assertEqual(review["diagnostics"], [])
                self.assertEqual(
                    [f["type"] for f in static["fields"]], ["float", "bool | None"]
                )
                self.assertEqual(len(static["examples"]["cases"]), 1)
                self.assertEqual(
                    self.command(
                        "run", "quote", "10", "--no-international", machine=False
                    ).strip(),
                    "12.5",
                )
                self.assertNotIn("Runtime signature differs", self.stderr)

    def test_relative_or_rebound_builtin_alias_never_supplies_weight(self):
        self.source.write_text(
            'from pathlib import Path\ndef quote(weight):\n    Path("called").touch()\n    return weight\n'
        )
        for imports in (
            "from .builtins import float as Mass",
            "from builtins import float as Mass\nMass = str",
            "Mass = int\nMass = float",
        ):
            with self.subTest(imports=imports):
                self.stub.write_text(imports + "\ndef quote(weight: Mass): ...")
                static, review = self.inspect()
                self.assertIsNone(static["fields"][0]["control"])
                self.assertTrue(review["diagnostics"])
                self.command("run", "quote", "10", machine=False, status=2)
                self.assertFalse((self.root / "called").exists())

    def test_broken_stub_preserves_inline_and_default_evidence(self):
        self.source.write_text(
            QUOTE.replace("weight, international", "weight: float, international")
        )
        self.stub.write_text("# bad hint\ndef quote( # private-canary")
        static, review = self.inspect()
        self.assertEqual(len(static["examples"]["cases"]), 1)
        self.assertEqual(review["source"], "source")
        self.assertEqual(review["stub_location"]["line"], 2)
        self.assertEqual(
            [f["type_source"] for f in review["fields"]], ["inline", "default"]
        )
        self.assertIn("Could not parse", str(review["diagnostics"]))
        self.assertNotIn("private-canary", str(review))
        self.command(
            "test", "quote", "--interfaces", "--examples", "python", "--plan", status=2
        )
        self.assertFalse((self.root / "imported").exists())

    def test_live_override_is_visible_only_after_trusted_import(self):
        self.source.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            'def quote(weight):\n    Path("called").touch()\n    return type(weight).__name__\n'
            'quote.__annotations__["weight"] = str\n'
        )
        self.stub.write_text("def quote(weight: float) -> str: ...")
        static, _ = self.inspect()
        self.assertEqual(static["fields"][0]["type"], "float")
        self.command("run", "quote", "--help", machine=False)
        self.assertIn("input 1: float -> str", self.stderr)
        self.assertFalse((self.root / "called").exists())
        self.assertEqual(
            self.command("run", "quote", "10", machine=False).strip(), "str"
        )
        self.assertIn("input 1: float -> str", self.stderr)

    def test_default_inference_cannot_stand_in_for_unapplied_hints(self):
        self.source.write_text(
            QUOTE.replace("weight, international", "weight=1, international")
        )
        defaulted = STUB.replace("weight: float", "weight: float = ...")
        for declaration in (
            defaulted.replace("bool", "int | None"),
            "from other import float\n" + defaulted,
            defaulted + " (",
        ):
            with self.subTest(declaration=declaration):
                self.stub.write_text(declaration)
                self.command(
                    "test",
                    "quote",
                    "--interfaces",
                    "--examples",
                    "python",
                    "--plan",
                    status=2,
                )
                self.assertFalse((self.root / "imported").exists())

    @unittest.skipUnless(ALL, "requires Flutter, terminal and MCP adapters")
    def test_seven_adapters_bind_false_over_nullable_true_default(self):
        self.source.write_text(DOMESTIC)
        self.stub.write_text(ALIASED)
        args = ("test", "quote", "--interfaces", "--examples", "all")
        self.assertFalse(self.command(*args, "--plan")["executed"])
        self.assertFalse((self.root / "imported").exists())
        self.assertEqual(self.command(*args)["counts"], {"passed": 7})

    @unittest.skipUnless(ALL, "requires Flutter, terminal and MCP adapters")
    def test_nullable_examples_keep_null_zero_false_and_defaults_distinct(self):
        self.source.write_text(
            """import hug
from pathlib import Path
Path("imported").touch()

@hug.example(weight=None).named("Null").returns(-1)
@hug.example(weight=0, international=False).named("Zero").returns(0)
@hug.example().named("Default").returns(14)
def quote(weight=7, international=True):
    if international is None:
        return -2
    if weight is None:
        return -1 if international is True else -3
    return weight + 7 if international is True else weight
"""
        )
        self.stub.write_text(
            "def quote(weight: int | None = ..., international: bool | None = ...) -> int: ..."
        )
        self.root.joinpath("file.quote.examples.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "cases": [
                        {
                            "id": "flag",
                            "inputs": {"international": None},
                            "expectation": {"kind": "returns", "value": -2},
                        }
                    ],
                }
            )
        )
        static, _ = self.inspect()
        self.assertFalse(static["examples"]["issues"])
        self.command("check", "file.py", "--examples", "--strict")
        form = self.command("inspect", "quote", "--form-examples")
        drafts = {item["name"]: item["inputs"] for item in form["form_examples"]}
        self.assertEqual(drafts["Null"], {"weight": None})
        self.assertEqual(drafts["Default"], {})
        self.assertIs(drafts["Zero"]["international"], False)
        self.assertEqual(drafts["Zero"]["weight"], 0)
        args = ("test", "quote", "--interfaces", "--examples", "all")
        plan = self.command(*args, "--plan")
        self.assertFalse(plan["executed"])
        self.assertEqual(len(plan["cases"]), 4)
        for case in plan["cases"]:
            self.assertCountEqual(case["adapters"], SEVEN)
        self.assertFalse((self.root / "imported").exists())
        report = self.command(*args)
        self.assertEqual(report["revision"], plan["revision"])
        self.assertEqual(report["counts"], {"passed": 28})

    def test_named_form_reviews_raw_names_and_keeps_typed_controls(self):
        self.source.write_text(
            'from pathlib import Path\nPath("imported").touch()\n'
            "def cost(weight, label, *, rush=False): return weight * 1.25\n"
        )
        self.stub.write_text(
            "def cost(weight: float, label, *, rush: bool = ...) -> float: ..."
        )
        static = self.command("inspect", "cost")
        self.assertEqual(static["selected_text"], ["label"])
        form = self.command("inspect", "cost", "--form-examples")
        self.assertEqual(form["selected_text"], ["weight", "label"])
        self.assertEqual(form["fields"], static["fields"])
        self.assertEqual(
            [f["control"] for f in form["fields"]], ["number", None, "checkbox"]
        )
        self.assertFalse((self.root / "imported").exists())

    def test_saved_checks_and_guidance_share_the_inspected_contract(self):
        self.source.write_text(
            QUOTE + "\ndef cost(weight, label): return weight * 1.25\n"
        )
        self.stub.write_text(STUB + "\ndef cost(weight: float, label: str): ...\n")
        case = {
            "id": "light",
            "name": "Light",
            "inputs": {"weight": 10, "label": "postcard"},
            "expectation": {"kind": "returns", "value": 12.5},
        }
        (self.root / "file.cost.examples.json").write_text(
            json.dumps({"version": 1, "cases": [case]})
        )
        self.command("check", "file.py", "--examples", "--strict")
        guide = self.command("inspect", "cost", "--examples", machine=False)
        self.assertIn("hug test cost --interfaces --examples all --plan", guide)
        self.assertNotIn("hug test cost --example ", guide)
        self.assertIn("Light", self.command("docs", "cost", machine=False))
        self.assertFalse((self.root / "imported").exists())
        self.assertIn("Light", self.command("run", "cost", "--help", machine=False))
        self.stub.write_text(
            STUB.replace("float", "str") + "\ndef cost(weight: float, other: str): ..."
        )
        issues = self.command("check", "file.py", "--examples", status=1)
        self.assertIn("HUG-EXAMPLE-001", str(issues))
        self.assertIn("HUG-EXAMPLE-003", str(issues))

    def test_help_and_run_report_only_unresolved_warnings(self):
        help_text = self.command("run", "quote", "--help", machine=False)
        self.assertIn("Expected 45", help_text)
        self.assertNotIn("Example at line", self.stderr)
        self.assertNotIn("Decorators may change", self.stderr)
        result = self.command("run", "quote", "10", "--international", machine=False)
        self.assertEqual(result.strip(), "45.0")
        self.assertNotIn("Example at line", self.stderr)
        self.source.write_text(QUOTE.replace("10", "'wrong'"))
        self.command("run", "quote", "--help", machine=False)
        self.assertIn("Example at line", self.stderr)

    def test_integer_literal_guidance_keeps_direct_python_semantics(self):
        args = ("test", "quote", "--interfaces", "--examples", "python,cli,http")
        sensitive = QUOTE.replace("45.0", "1.0").replace(
            "weight * (4.50 if international else 1.25)",
            "1.0 if type(weight) is float else 2.0",
        )
        for adjacent in (True, False):
            source = sensitive
            if not adjacent:
                self.stub.unlink()
                source = source.replace(
                    "weight, international=False",
                    "weight: float, international: bool=False",
                )
            self.source.write_text(source)
            check = self.command("check", "file.py", "--examples", "--strict")
            (note,) = check["diagnostics"]
            self.assertEqual(
                (note["code"], note["severity"]), ("HUG-EXAMPLE-004", "note")
            )
            self.assertIn("weight", note["reason"])
            self.assertIn("10.0", note["correction"])
            plan = self.command(*args, "--plan")
            (guidance,) = plan["notes"]
            self.assertEqual((guidance["case"], guidance["parameter"]), (1, 1))
            self.assertIn("10.0", guidance["message"])
            self.assertNotIn("weight", str(plan))
            self.assertFalse((self.root / "imported").exists())
            report = self.command(*args, status=1)
            self.assertEqual(report["notes"], plan["notes"])
            self.assertEqual(
                {row["adapter"]: row["status"] for row in report["checks"]},
                {"python": "failed", "cli": "passed", "http": "passed"},
            )
            self.assertIn("10.0", self.command(*args, machine=False, status=1))
            self.source.write_text(source.replace("weight=10,", "weight=10.0,"))
            self.assertNotIn("notes", self.command(*args, "--plan"))
            self.assertEqual(self.command(*args)["counts"], {"passed": 3})
            self.assertEqual(
                self.command("check", "file.py", "--examples")["diagnostics"], []
            )

    def test_boolean_is_not_an_integer_example_and_defaults_stay_omitted(self):
        args = ("test", "quote", "--interfaces", "--examples", "all", "--plan")
        self.source.write_text(QUOTE.replace("weight=10", "weight=True"))
        self.assertNotIn("notes", self.command(*args, status=2))
        check = self.command("check", "file.py", "--examples", "--strict", status=1)
        self.assertEqual([d["code"] for d in check["diagnostics"]], ["HUG-EXAMPLE-001"])
        self.stub.unlink()
        self.source.write_text(
            QUOTE.replace("weight=10, ", "").replace(
                "weight, international=False",
                "weight: float=10, international: bool=False",
            )
        )
        self.assertNotIn("notes", self.command(*args))
        self.assertFalse((self.root / "imported").exists())

    @unittest.skipUnless(ALL, "requires Flutter, terminal and MCP adapters")
    def test_explicit_float_reaches_all_seven_adapters(self):
        self.source.write_text(
            QUOTE.replace("weight=10,", "weight=10.0,").replace(
                "weight * (4.50 if international else 1.25)",
                "45.0 if type(weight) is float else 0.0",
            )
        )
        report = self.command("test", "quote", "--interfaces", "--examples", "all")
        self.assertNotIn("notes", report)
        self.assertEqual(report["counts"], {"passed": 7})

    def test_valid_invalid_and_restored(self):
        static, review = self.inspect()
        form = self.command("inspect", "quote", "--form-examples")
        self.assertEqual(form["fields"], static["fields"])
        self.assertEqual(
            form["form_examples"],
            [{"name": None, "inputs": {"weight": 10, "international": True}}],
        )
        self.assertEqual(static["warnings"], [])
        self.assertEqual(static["fields"][0]["type_source"], "adjacent")
        self.assertEqual(static["fields"][0]["control"], "number")
        self.assertEqual(static["fields"][1]["control"], "checkbox")
        self.assertEqual(static["examples"]["cases"][0]["line"], 5)
        self.assertEqual(review["diagnostics"], [])
        self.assertTrue(all(f["example"] for f in review["fields"]))
        self.source.write_text(QUOTE.replace("10", "'wrong'"))
        invalid, review = self.inspect()
        self.assertFalse(invalid["examples"]["cases"])
        self.assertIn("declared scalar type", str(review["diagnostics"]))
        self.command("test", "quote", "--interfaces", "--examples", "python", status=2)
        self.assertFalse((self.root / "imported").exists())
        self.source.write_text(QUOTE)
        self.assertEqual(self.inspect()[0], static)

    def test_stale_or_ambiguous_stub_does_not_select_an_alternative(self):
        for declaration in (
            STUB.replace("weight", "mass"),
            STUB.replace("bool", "str"),
            "@overload\n" + STUB + "\n@overload\n" + STUB.replace("float", "str"),
        ):
            with self.subTest(declaration=declaration):
                self.stub.write_text(declaration)
                static, review = self.inspect()
                self.assertIsNone(static["fields"][0]["control"])
                self.assertTrue(review["diagnostics"])
                self.assertFalse(static["examples"]["cases"])

    @unittest.skipUnless(ALL, "requires Flutter, terminal and MCP adapters")
    def test_seven_adapters_detect_changed_implementation(self):
        args = ("test", "quote", "--interfaces", "--examples", "all")
        report = self.command(*args)
        self.assertEqual(report["counts"], {"passed": 7})
        self.assertCountEqual([check["adapter"] for check in report["checks"]], SEVEN)
        self.source.write_text(QUOTE.replace("4.50", "5.00"))
        self.assertEqual(self.command(*args, status=1)["counts"], {"failed": 7})
        self.source.write_text(QUOTE)
        self.assertEqual(self.command(*args)["counts"], {"passed": 7})

"""First-class examples at the installed studio boundary, with import tripwires."""

import importlib.util
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_runtime import HUG, NAME, Project, api, server

SHIPPING = b'''import hug
from pathlib import Path

Path("imported").touch()

@hug.example(weight=10, international=True).named("International").returns(45)
@hug.example(weight=-1).named("Negative weight").raises(ValueError)
@hug.example(weight=2).named("Try a small parcel")
def calculate_shipping(weight: float, international: bool = False):
    """Calculate shipping.

    >>> calculate_shipping(10)
    12.5
    """
    Path("called").touch()
    if weight < 0:
        raise ValueError("Weight cannot be negative.")
    return weight * (4.50 if international else 1.25)
'''

ZERO = {
    "id": "zero",
    "name": "Empty parcel",
    "inputs": {"weight": 0, "international": False},
    "expectation": {"kind": "returns", "value": 0},
}


class Examples(Project):
    def setUp(self):
        super().setUp()
        self.source.write_bytes(SHIPPING)
        self.companion = self.source.with_suffix(".calculate_shipping.examples.json")
        self.url = self.enterContext(
            server(
                self.project,
                HUG,
                "design",
                "--web",
                "--no-open",
                NAME,
                python=sys.executable,
            )
        )

    def catalog(self):
        return api(self.url, "open", target=0)

    def load(self, opened, index, status=200):
        return api(
            self.url,
            "examplepreview",
            target=0,
            revision=opened["revision"],
            id=opened["examples"][index]["id"],
            status=status,
        )

    def write(self, *cases):
        self.companion.write_text(json.dumps({"version": 1, "cases": cases}))

    def test_one_definition_three_origins_no_execution(self):
        self.write(ZERO)
        files = {p.name: p.read_bytes() for p in self.project.iterdir()}
        opened = self.catalog()
        cases = opened["examples"]
        self.assertEqual(
            [c["source"] for c in cases], ["decorator"] * 3 + ["doctest", "companion"]
        )
        self.assertEqual(len({c["id"] for c in cases}), 5)
        self.assertNotIn("inputs", json.dumps(cases))
        self.assertNotIn("12.5", json.dumps(opened))
        self.assertNotIn("ValueError", json.dumps(opened))
        for i, (inputs, expected) in enumerate(
            [
                (
                    {"weight": 10, "international": True},
                    {"kind": "returns", "value": 45},
                ),
                ({"weight": -1}, {"kind": "raises", "value": "ValueError"}),
                ({"weight": 2}, {"kind": "input"}),
                ({"weight": 10}, {"kind": "returns", "value": 12.5}),
                (ZERO["inputs"], ZERO["expectation"]),
            ]
        ):
            loaded = self.load(opened, i)
            self.assertEqual(loaded, {"inputs": inputs, "expectation": expected})
        self.assertIs(loaded["inputs"]["international"], False)
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.project.iterdir()}, files
        )

    def test_explicit_adapter_test_detects_price_drift_without_changing_expectation(
        self,
    ):
        # This is a disposable, known module. Only the explicit test command
        # is authorized to execute it. Neither a preview nor inspect may run it.
        self.write(ZERO)
        source = SHIPPING
        selected = {"example": "International", "adapters": ["python", "cli", "http"]}
        sidecar = self.source.with_suffix(".calculate_shipping.hug.json")
        sidecar.write_text(json.dumps({"version": 1, "cases": [selected]}))
        called = self.project / "called"

        def command(*args):
            return subprocess.run(
                [HUG, *args],
                cwd=self.project,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                text=True,
                capture_output=True,
                timeout=30,
                check=False,
            )

        for status, verdict in ((0, "PASS"), (1, "FAIL")):
            inspected = command("inspect", NAME, "--examples", "--json")
            self.assertEqual(inspected.returncode, 0, inspected.stderr)
            records = json.loads(inspected.stdout)["examples"]["cases"]
            opened = self.catalog()
            self.assertEqual(len(records), len(opened["examples"]))
            for i, record in enumerate(records):
                self.assertEqual(
                    self.load(opened, i),
                    {k: record[k] for k in ("inputs", "expectation")},
                )
            self.assertEqual(
                self.load(opened, 0)["expectation"], {"kind": "returns", "value": 45}
            )
            self.assertFalse(called.exists())
            self.assertFalse((self.project / "imported").exists())
            tested = command("test", NAME, "--interfaces")
            report = tested.stdout + tested.stderr
            self.assertEqual(tested.returncode, status, report)
            for adapter in selected["adapters"]:
                self.assertIn(f"case 1 {adapter}: {verdict}", report)
            self.assertNotIn("47.5", report)
            # Interface tests run in disposable directories. Neither marker
            # should survive in the workspace, even on expectation failure.
            self.assertFalse(called.exists())
            self.assertFalse((self.project / "imported").exists())
            if status == 0:
                self.source.write_bytes(source.replace(b"4.50", b"4.75"))

    def test_review_single_assertion_and_refuse_stale_or_replayed_approval(self):
        self.write(ZERO)
        source = SHIPPING.replace(
            b'Path("called").touch()',
            b'with Path("called").open("a") as log: print(weight, international, file=log)',
        )
        self.source.write_bytes(source)
        called = self.project / "called"

        def select(index):
            opened = self.catalog()
            return {
                "target": 0,
                "revision": opened["revision"],
                "id": opened["examples"][index]["id"],
            }

        def approval(request):
            review = api(self.url, "exampletest", **request)
            self.assertIn("disposable", review["review"])
            return dict(**request, approval=review["approval"], trust=True)

        api(self.url, "exampletest", status=409, **select(2))
        denied = approval(select(0))
        api(self.url, "exampletest", status=409, **(denied | {"trust": False}))
        api(self.url, "exampletest", status=409, **denied)
        crossed = approval(select(0))
        api(
            self.url,
            "run",
            status=409,
            **{k: v for k, v in crossed.items() if k != "id"},
        )
        api(self.url, "exampletest", status=409, **(crossed | select(1)))
        stale = approval(select(-1))
        self.write(ZERO | {"name": "Renamed"})
        api(self.url, "exampletest", status=409, **stale)
        stale = approval(select(0))
        self.source.write_bytes(source + b"\n")
        api(self.url, "exampletest", status=409, **stale)
        self.assertFalse((self.project / "imported").exists())
        self.assertFalse(called.exists())
        for index in (0, 1, 3, -1):
            request = approval(select(index))
            self.assertEqual(api(self.url, "exampletest", **request), {"passed": True})
            api(self.url, "exampletest", status=409, **request)
        self.assertEqual(len(called.read_text().splitlines()), 4)
        self.source.write_bytes(source.replace(b"4.50", b"4.75"))
        request = approval(select(0))
        self.assertEqual(api(self.url, "exampletest", **request), {"passed": False})
        self.assertEqual(len(called.read_text().splitlines()), 5)
        self.assertEqual(self.load(self.catalog(), 0)["expectation"]["value"], 45)

    def test_result_disclosure_is_explicit_single_use_and_does_not_change_expectations(
        self,
    ):
        self.write(ZERO)
        original = self.companion.read_bytes()

        def review(index):
            opened = self.catalog()
            case = {
                "target": 0,
                "revision": opened["revision"],
                "id": opened["examples"][index]["id"],
            }
            api(self.url, "exampletest", **case, show_result=True, status=409)
            proposal = api(self.url, "exampletest", **case)
            self.assertNotIn("observed", proposal)
            return case | {"approval": proposal["approval"], "trust": True}

        for i, kind, value in [
            (0, "returns", 45),
            (1, "raises", "ValueError"),
            (3, "returns", 12.5),
            (-1, "returns", 0),
        ]:
            request = review(i)
            if i == 0:
                self.assertFalse((self.project / "imported").exists())
            result = api(self.url, "exampletest", **request, show_result=True)
            self.assertEqual(
                result, {"passed": True, "observed": {"kind": kind, "value": value}}
            )
            api(self.url, "exampletest", **request, status=409)
        self.source.write_bytes(SHIPPING.replace(b"4.50", b"4.75"))
        self.assertEqual(
            api(self.url, "exampletest", **review(0), show_result=True),
            {"passed": False, "observed": {"kind": "returns", "value": 47.5}},
        )
        self.assertEqual(api(self.url, "exampletest", **review(0)), {"passed": False})
        self.assertNotIn("47.5", json.dumps(self.catalog()))
        self.assertEqual(self.load(self.catalog(), 0)["expectation"]["value"], 45)
        self.source.write_bytes(
            SHIPPING.replace(
                b"return weight *",
                b'print("private output")\n    return "private result"\n    return weight *',
            )
        )
        self.assertEqual(
            api(self.url, "exampletest", **review(0), show_result=True),
            {"passed": False, "observed": {"kind": "withheld"}},
        )
        self.assertEqual(self.companion.read_bytes(), original)

    def test_same_id_changed_input_or_source_invalidates_selection(self):
        self.write(ZERO)
        opened = self.catalog()
        self.write(ZERO | {"inputs": {"weight": 1}})
        status = api(self.url, "status", target=0)
        self.assertNotEqual(opened["example_revision"], status["example_revision"])
        self.load(opened, -1, 409)
        fresh = self.catalog()
        self.assertEqual(self.load(fresh, -1)["inputs"], {"weight": 1})
        self.source.write_bytes(SHIPPING.replace(b"weight:", b"mass:"))
        self.load(fresh, -1, 409)
        stale = self.catalog()
        self.assertTrue(stale["example_issues"])
        self.assertFalse(stale.get("examples"))
        self.assertFalse(stale.get("example_editable"))
        self.assertFalse((self.project / "imported").exists())

    def test_clean_ineligible_inputs_explain_available_label_edits(self):
        nested = b"""from dataclasses import dataclass

@dataclass
class Address:
    city: str

@dataclass
class Parcel:
    destination: Address

def calculate_shipping(parcel: Parcel): pass
"""
        upload = b"""from typing import Annotated

def calculate_shipping(photo: Annotated[bytes, hug.File(max_bytes=24_000)]): pass
"""
        for code, key, reason in (
            (nested, "parcel.destination.city", "nested"),
            (upload, "photo", "upload"),
        ):
            with self.subTest(key=key):
                source = b'import hug\nraise RuntimeError("do not import")\n' + code
                self.source.write_bytes(source)
                opened = self.catalog()
                self.assertEqual([f["name"] for f in opened["fields"]], [key])
                self.assertNotIn("example_editable", opened)
                self.assertNotIn("examples", opened)
                self.assertNotIn("example_repair", opened)
                (hint,) = opened["example_issues"]
                self.assertIn(reason, hint)
                self.assertIn("label", hint)
                self.assertIn("hint", hint)
                api(
                    self.url,
                    "examplepreview",
                    status=409,
                    target=0,
                    revision=opened["revision"],
                    id="unknown",
                )
                self.assertEqual(self.source.read_bytes(), source)
                self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_eligibility_hint_never_replaces_source_or_companion_diagnostics(self):
        code = b"""import hug
from typing import Annotated

def calculate_shipping(photo: Annotated[bytes, hug.File(max_bytes=24_000)]): pass
"""
        self.source.write_bytes(
            code.replace(
                b"def calculate_shipping",
                b'@hug.example(photo="REJECTED_INPUT").named("REJECTED_NAME")\ndef calculate_shipping',
            )
        )
        opened = self.catalog()
        (diagnostic,) = opened["example_issues"]
        self.assertIn("Example at line", diagnostic)
        self.assertNotIn("REJECTED", json.dumps(opened))
        self.source.write_bytes(code)
        self.write(ZERO | {"inputs": {"photo": "REJECTED_INPUT"}})
        original = self.companion.read_bytes()
        opened = self.catalog()
        (diagnostic,) = opened["example_issues"]
        self.assertIn("scalar inputs", diagnostic)
        self.assertNotIn("REJECTED", json.dumps(opened))
        self.assertNotIn("examples", opened)
        self.assertEqual(self.companion.read_bytes(), original)
        self.assertEqual(self.source.read_bytes(), code)

    def test_unsafe_duplicate_or_unsupported_values_are_withheld(self):
        for case in [
            ZERO | {"inputs": {"secret": "SENSITIVE"}},
            ZERO | {"expectation": {"kind": "returns", "value": "Bearer SENSITIVE"}},
            ZERO | {"inputs": {"weight": 2**53 + 1}},
            ZERO | {"inputs": {"weight": 10}},
        ]:
            self.write(case)
            opened = self.catalog()
            self.assertTrue(opened["example_issues"])
            self.assertFalse(opened.get("examples"))
            self.assertNotIn("SENSITIVE", json.dumps(opened))
        self.assertFalse((self.project / "imported").exists())

    def edit(self, edit, status=200):
        opened = self.catalog()
        args = {
            "target": 0,
            "revision": opened["revision"],
            "example_revision": opened.get("example_revision"),
            "edit": edit,
        }
        review = api(self.url, "examplechange", **args, status=status)
        if status == 200:
            self.assertEqual(review["file"], self.companion.name)
            self.assertIn(self.companion.name, review["diff"])
            return args | {"digest": review["digest"], "acknowledged": True}
        return review

    def test_large_integer_edits_cannot_be_silently_converted_to_floats(self):
        for field in ("inputs", "expectation"):
            for number in (2**100, -(2**100)):
                draft = ZERO.copy()
                draft[field] = (
                    {"weight": number}
                    if field == "inputs"
                    else {"kind": "returns", "value": number}
                )
                self.edit({"kind": "create", "id": draft.pop("id"), "case": draft}, 400)
        self.assertFalse(self.companion.exists())
        self.assertFalse((self.project / "imported").exists())

    def test_companion_review_replace_delete_undo_and_redo(self):
        entry = ZERO.copy()
        create = {"kind": "create", "id": entry.pop("id"), "case": entry}
        self.assertTrue(self.catalog()["example_editable"])
        request = self.edit(create)
        self.assertFalse(self.companion.exists())
        api(
            self.url, "examplechange", status=409, **(request | {"acknowledged": False})
        )
        api(self.url, "examplechange", **request)
        first = self.companion.read_bytes()
        self.assertEqual(json.loads(first)["cases"], [ZERO])
        opened = self.catalog()
        self.assertEqual(opened["examples"][-1]["case_id"], "zero")
        self.assertNotIn("case_id", opened["examples"][0])
        self.edit({"kind": "remove", "selection": opened["examples"][0]["id"]}, 409)
        case = entry | {"name": "Zero weight"}
        change = self.edit(
            {"kind": "replace", "selection": opened["examples"][-1]["id"], "case": case}
        )
        api(self.url, "examplechange", **change)
        second = self.companion.read_bytes()
        self.assertEqual(json.loads(second)["cases"], [ZERO | {"name": "Zero weight"}])
        delete = self.edit(
            {"kind": "remove", "selection": self.catalog()["examples"][-1]["id"]}
        )
        result = api(self.url, "examplechange", **delete)
        self.assertFalse(self.companion.exists())
        for expected in (second, None):
            selected = {"target": 0, "token": result["reverse"]}
            review = api(self.url, "exampleundo", **selected)
            result = api(
                self.url,
                "exampleundo",
                **selected,
                digest=review["digest"],
                acknowledged=True,
            )
            self.assertEqual(
                self.companion.read_bytes() if self.companion.exists() else None,
                expected,
            )
        self.assertEqual(self.source.read_bytes(), SHIPPING)
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_rename_preserves_neighbor_bytes_and_windows_line_endings(self):
        neighbor = (
            b'    {"id":"other", "name":null, "inputs":{"weight":7.00}, '
            b'"expectation":{"kind":"input"}}'
        )
        prefix = b'{\r\n  "version": 1,\r\n  "cases": [\r\n' + neighbor + b",\r\n    "
        before = prefix + json.dumps(ZERO).encode() + b"\r\n  ]\r\n}\r\n"
        self.companion.write_bytes(before)
        choice = self.catalog()["examples"][-1]
        case = ZERO | {"name": "Renamed"}
        self.assertEqual(case.pop("id"), choice["case_id"])
        change = self.edit({"kind": "replace", "selection": choice["id"], "case": case})
        saved = api(self.url, "examplechange", **change)
        updated = self.companion.read_bytes()
        self.assertTrue(updated.startswith(prefix))
        self.assertNotIn(b"\n", updated.replace(b"\r\n", b""))
        self.assertEqual(json.loads(updated)["cases"][1]["name"], "Renamed")
        selected = {"target": 0, "token": saved["reverse"]}
        proposal = api(self.url, "exampleundo", **selected)
        api(
            self.url,
            "exampleundo",
            **selected,
            digest=proposal["digest"],
            acknowledged=True,
        )
        self.assertEqual(self.companion.read_bytes(), before)
        self.assertFalse((self.project / "imported").exists())

    def test_repair_one_case_keeps_literals_and_rejects_unrelated_fields(self):
        original = (
            b"def calculate_shipping(weight:float, boxes:int): return weight * boxes\n"
        )
        self.source.write_bytes(original)
        stale = ZERO | {
            "inputs": {"mass": 98765.125, "count": 2},
            "expectation": {"kind": "returns", "value": 3},
        }
        self.write(stale)
        before = self.companion.read_bytes()
        opened = self.catalog()
        repair = opened["example_repair"]
        self.assertEqual(repair["previous"], ["count", "mass"])
        self.assertEqual(repair["missing"], ["weight", "boxes"])
        self.assertNotIn("98765.125", json.dumps(opened))
        edit = {"kind": "repair", "selection": repair["id"]}
        for names in (
            {},
            {"count": "boxes"},
            {"count": "weight", "mass": "weight"},
            {"count": "weight", "mass": "boxes"},
        ):
            self.edit(edit | {"names": names}, 409)
        edit["names"] = {"count": "boxes", "mass": "weight"}
        request = self.edit(edit)
        self.assertEqual(self.companion.read_bytes(), before)
        self.write(stale | {"inputs": {"mass": 4.5, "count": 2}})
        api(self.url, "examplechange", **request, status=409)
        self.edit(edit, 409)
        self.companion.write_bytes(before)
        result = api(self.url, "examplechange", **self.edit(edit))
        self.assertEqual(
            self.load(self.catalog(), 0),
            {
                "inputs": {"weight": 98765.125, "boxes": 2},
                "expectation": stale["expectation"],
            },
        )
        self.assertEqual(self.source.read_bytes(), original)
        self.source.write_bytes(original.replace(b"weight:", b"_weight:"))
        response = api(
            self.url, "exampleundo", target=0, token=result["reverse"], status=409
        )
        self.assertNotIn("98765.125", response)
        self.assertNotIn("example_repair", self.catalog())

    def test_companion_conflicts_with_python_inputs_or_display_name(self):
        case = ZERO.copy()
        case.pop("id")
        for edit in (
            {"id": "International", "case": case},
            {"id": "zero", "case": case | {"inputs": {"weight": 2}}},
        ):
            self.edit({"kind": "create", **edit}, 409)
            self.assertFalse(self.companion.exists())
        self.assertFalse((self.project / "imported").exists())

    def test_disclosure_denied_and_stale_save_preserves_external_bytes(self):
        case = ZERO.copy()
        edit = {"kind": "create", "id": case.pop("id"), "case": case}
        rejected = self.edit(edit | {"case": case | {"name": "Bearer SENSITIVE"}}, 409)
        self.assertNotIn("SENSITIVE", rejected)
        request = self.edit(edit)
        self.write(ZERO | {"name": "External"})
        expected = self.companion.read_bytes()
        api(self.url, "examplechange", **request, status=409)
        self.assertEqual(self.companion.read_bytes(), expected)
        delete = self.edit(
            {"kind": "remove", "selection": self.catalog()["examples"][-1]["id"]}
        )
        self.source.write_bytes(SHIPPING + b"\n# changed\n")
        api(self.url, "examplechange", **delete, status=409)
        self.assertEqual(self.companion.read_bytes(), expected)
        self.assertFalse((self.project / "imported").exists())

    def test_refuse_ambiguous_case_folded_example_ownership(self):
        self.write(ZERO)
        self.source.write_bytes(
            SHIPPING + b"\ndef Calculate_Shipping(weight:float): return weight\n"
        )
        opened = self.catalog()
        self.assertNotIn("examples", opened)
        self.assertIn("case-insensitive", opened["example_issues"][0])
        case = ZERO.copy()
        self.edit({"kind": "create", "id": case.pop("id"), "case": case}, 409)

    @unittest.skipUnless(os.name == "posix", "Checks POSIX no-follow and link counts")
    def test_linked_examples_rejected(self):
        self.write(ZERO)
        copy = self.companion.with_suffix(".copy")
        self.companion.rename(copy)
        for link in (self.companion.symlink_to, self.companion.hardlink_to):
            link(copy)
            self.assertTrue(self.catalog()["example_issues"])
            self.companion.unlink()
        self.assertFalse((self.project / "imported").exists())


class Interfaces(Project):
    """A single approval authorizes one declared wire check, never the suite."""

    def setUp(self):
        super().setUp()
        # Interface workers use fresh directories. This absolute marker, still
        # confined to our temporary project, also records imports in those copies.
        self.events = self.project / "events"
        log = f"with Path({str(self.events)!a}).open('a') as log: ".encode()
        self.source.write_bytes(
            SHIPPING.replace(
                b'Path("imported").touch()', log + b'print("import", file=log)'
            ).replace(
                b'Path("called").touch()',
                log + b"print(float(weight), international, file=log)",
            )
        )
        self.fixture = self.source.with_suffix(f".{NAME}.hug.json")
        self.open_studio()

    def open_studio(self):
        self.url = self.enterContext(
            server(
                self.project,
                HUG,
                "design",
                "--web",
                "--no-open",
                NAME,
                python=sys.executable,
            )
        )
        self.target = {
            "target": 0,
            "revision": api(self.url, "open", target=0)["revision"],
        }

    def declare(self, *cases, **extra):
        self.fixture.write_text(json.dumps({"version": 1, "cases": cases, **extra}))

    def check(self, status=200, **selection):
        result = api(
            self.url, "interfacetest", status=status, **self.target, **selection
        )
        for private in (
            "CANARY",
            "International",
            "invalid_float",
            "98765.125",
            "17342.75",
        ):
            self.assertNotIn(private, json.dumps(result))
        return result

    def approved(self, case=1, adapter="python", *, plan=None):
        if plan is None:
            plan = self.check()
        return {
            "case": case,
            "adapter": adapter,
            "approval": plan["approval"],
            "trust": True,
        }

    def test_review_then_run_exactly_one_check_and_return_only_its_verdict(self):
        self.declare(
            {"example": "International", "adapters": ["http", "cli", "python"]},
            {
                "http": {"weight": "CANARY"},
                "error": {"field": "weight", "code": "invalid_float"},
            },
            {"python": {"weight": 98765.125}, "expect": 17342.75},
            docs="CANARY",
        )
        before = self.fixture.read_bytes()
        plan = self.check()
        self.assertIn("Direct Python calls preserve integers", plan["review"])
        self.assertTrue(plan["docs"])
        self.assertFalse(plan["doctest"])
        self.assertFalse(plan["presentation"])
        self.assertEqual(
            set(plan),
            {"approval", "review", "cases", "docs", "doctest", "presentation"},
        )
        self.assertIn("Typed adapters bind floats", plan["review"])
        for warning in ("import", "reset", "external effects"):
            self.assertIn(warning, plan["review"].lower())
        self.assertEqual(
            plan["cases"],
            [
                {
                    "index": 1,
                    "source": "example",
                    "adapters": ["python", "cli", "http"],
                    "expectation": "returns",
                },
                {
                    "index": 2,
                    "source": "explicit",
                    "adapters": ["http"],
                    "expectation": "error",
                },
                {
                    "index": 3,
                    "source": "explicit",
                    "adapters": ["python"],
                    "expectation": "returns",
                },
            ],
        )
        self.assertFalse(self.events.exists())
        events = []
        for case, adapter, passed, call in [
            (1, "http", True, "10.0 True"),
            (2, "http", True, None),  # field validation happens before the handler
            (3, "python", False, "98765.125 False"),
            (1, "cli", True, "10.0 True"),
            (1, "python", True, "10.0 True"),
        ]:
            with self.subTest(case=case, adapter=adapter):
                request = self.approved(case, adapter, plan=plan)
                plan = None
                self.assertEqual(
                    self.check(**request),
                    {"case": case, "adapter": adapter, "passed": passed},
                )
                self.check(409, **request)
                events.append("import")
                if call:
                    events.append(call)
                self.assertEqual(self.events.read_text().splitlines(), events)
                self.assertEqual(self.fixture.read_bytes(), before)

    def test_trust_and_choice_must_match_latest_plan_even_after_denial(self):
        self.declare(
            {"python": {"weight": 2}, "expect": 2.5},
            {"http": {"weight": 2}, "expect": 2.5},
        )
        self.check(409, trust=True)
        self.check(409, case=1, adapter="python", trust=True)
        for denial in (
            {"trust": False},
            {"approval": "wrong"},
            {"case": None},
            {"adapter": None},
            {"case": 0},
            {"case": 3},
            {"adapter": "http"},  # declared only for the other case
            {"adapter": "docs"},
        ):
            with self.subTest(denial=denial):
                allowed = self.approved()
                self.check(409, **(allowed | denial))
                self.check(409, **allowed)
        first, replacement = self.approved(), self.approved()
        self.assertNotEqual(first["approval"], replacement["approval"])
        self.check(409, **first)
        api(
            self.url,
            "run",
            **self.target,
            approval=self.check()["approval"],
            trust=True,
            status=409,
        )
        self.assertFalse(self.events.exists())

    def test_same_metadata_does_not_authorize_changed_fixture_or_example(self):
        companion = self.source.with_suffix(f".{NAME}.examples.json")

        def expected(value):
            case = ZERO | {"expectation": {"kind": "returns", "value": value}}
            companion.write_text(json.dumps({"version": 1, "cases": [case]}))

        named = {"example": "zero", "adapters": ["python"]}
        explicit = {"python": {"weight": 1}, "expect": 1.25}
        expected(0)
        self.declare(named, explicit)
        plan = self.check()
        expected(98765.125)
        stale = self.approved(plan=plan)
        self.check(409, **stale)
        expected(0)
        self.check(409, **stale)  # restoring the old bytes cannot revive consent
        expected(98765.125)
        changed = self.check()
        self.assertEqual(plan["cases"], changed["cases"])
        self.declare(named, explicit | {"expect": 17342.75})
        self.check(409, **self.approved(2, plan=changed))
        fresh = self.check()
        self.assertEqual(plan["cases"], fresh["cases"])
        self.source.write_bytes(self.source.read_bytes() + b"\n# edited\n")
        self.check(409, **self.approved(plan=fresh))
        self.check(409)
        self.assertFalse(self.events.exists())

    def test_ui_wires_plan_without_optional_runtimes_and_bind_presentation(self):
        self.settings.write_text(f'[{NAME}]\ntitle="CANARY"\n')
        self.target["revision"] = api(self.url, "open", target=0)["revision"]
        inputs = {"weight": "98765.125"}
        self.declare(
            {
                "browser": inputs,
                "native": inputs,
                "python": {"weight": 1},
                "expect": 1.25,
            }
        )
        plan = self.check()
        self.assertTrue(plan["presentation"])
        self.assertTrue(plan["doctest"])
        self.assertFalse(plan["docs"])
        self.assertEqual(plan["cases"][0]["adapters"], ["python", "browser", "native"])
        self.settings.write_bytes(b"")
        self.check(409, **self.approved(plan=plan))
        self.assertFalse(self.events.exists())

        self.target["revision"] = api(self.url, "open", target=0)["revision"]
        # The other declared adapters need no preparation for a Python check.
        self.assertEqual(
            self.check(**self.approved()),
            {"case": 1, "adapter": "python", "passed": True},
        )
        self.assertEqual(self.events.read_text().splitlines(), ["import", "1.0 False"])

    def test_relative_browser_cache_is_denied_before_import(self):
        self.declare({"example": "International", "adapters": ["browser"]})
        # Only the environment at studio launch controls browser selection.
        with patch.dict(os.environ, PLAYWRIGHT_BROWSERS_PATH="project-cache"):
            self.open_studio()
        selected = self.approved(adapter="browser")
        self.assertIn("absolute", self.check(409, **selected))
        self.check(409, **selected)
        self.assertFalse(self.events.exists())

    @unittest.skipUnless(
        importlib.util.find_spec("hug_flutter"), "Requires hug-flutter"
    )
    def test_native_selection_needs_no_browser_and_runs_only_once(self):
        self.declare({"example": "International", "adapters": ["browser", "native"]})
        selected = self.approved(adapter="native")
        self.assertFalse(self.events.exists())
        self.assertEqual(
            self.check(**selected), {"case": 1, "adapter": "native", "passed": True}
        )
        self.check(409, **selected)
        self.assertEqual(self.events.read_text().splitlines(), ["import", "10.0 True"])

    @unittest.skipUnless(os.name == "posix", "Checks POSIX no-follow and link counts")
    def test_linking_same_fixture_after_review_cancels_consent(self):
        self.declare({"python": {"weight": 2}, "expect": 2.5})
        other = self.fixture.with_suffix(".copy")
        for link in (self.fixture.symlink_to, self.fixture.hardlink_to):
            selection = self.approved()
            self.fixture.rename(other)
            link(other)
            self.check(409, **selection)
            self.check(409)
            self.fixture.unlink()
            other.rename(self.fixture)
        self.assertFalse(self.events.exists())

    def test_invalid_later_case_blocks_the_whole_plan_without_disclosure(self):
        self.check(409)
        self.declare(
            {"python": {"weight": 1}, "expect": 1.25},
            {"example": "CANARY", "adapters": ["cli"]},
        )
        self.check(409)
        self.assertFalse(self.events.exists())


if __name__ == "__main__":
    unittest.main()

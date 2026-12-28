"""Explicitly opt into a named example without executing the rest of the file."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug import _fixtures
from test_runtime import HUG

QUOTE = '''
import hug

@hug.example(weight=10, international=True).named("International").returns(45)
@hug.example(weight=2).named("Draft")
@hug.example(weight=-1).named("Invalid").raises(ValueError)
def quote(weight: float, international: bool = False):
    """Shipping.
    >>> quote(3)
    3.75
    """
    with events.open("a") as log:
        print(weight, international, file=log)
    if weight < 0:
        raise ValueError("private-canary")
    return weight * (4.50 if international else 1.25)
'''

SELECTED = {"example": "International", "adapters": ["python", "cli", "http"]}


class ExampleFixtures(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.events = self.root / "events"
        self.imported = self.root / "imported"
        self.module = self.root / "file.py"
        self.sidecar = self.root / "file.quote.hug.json"
        self.companion = self.root / "file.quote.examples.json"
        self.source(QUOTE)

    def source(self, text):
        self.module.write_text(
            f"from pathlib import Path\nPath({str(self.imported)!r}).touch()\nevents = Path({str(self.events)!r})\n"
            + text,
            encoding="utf-8",
        )

    def invoke(self, *cases, status=0):
        self.sidecar.write_text(json.dumps({"version": 1, "cases": cases}))
        result = subprocess.run(
            [HUG, "test", "quote", "--interfaces"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            timeout=20,
            check=False,
            capture_output=True,
            encoding="utf-8",
        )
        self.assertEqual(result.returncode, status, result)
        report = result.stdout + result.stderr
        self.assertNotIn("private-canary", report)
        return report

    def test_only_selected_inputs_run_once_per_adapter(self):
        report = self.invoke(
            SELECTED,
            {
                "cli": ["bad"],
                "http": {"weight": "bad"},
                "error": {"field": "weight", "code": "invalid_float"},
            },
        )
        for adapter in SELECTED["adapters"]:
            self.assertIn(f"case 1 {adapter}: PASS", report)
        self.assertIn("doctest: SKIP", report)
        self.assertIn("case 1 browser: SKIP", report)
        self.assertIn("case 2 http: PASS", report)
        self.assertEqual(len(self.events.read_text().splitlines()), 3)
        for row in self.events.read_text().splitlines():
            self.assertIn(row, ("10 True", "10.0 True"))

    def test_positional_doctest_replay_preserves_order_and_omitted_defaults(self):
        source = '''def quote(weight: int, base: int = 2, /, *, rush: bool = False):
    """Calculate postage.
    >>> quote(10)
    20
    >>> quote(10, 3, rush=True)
    31
    """
    with events.open("a") as log:
        print(weight, base, rush, file=log)
    return weight * base + rush
'''
        self.source(source)
        first = SELECTED | {"example": "doctest:6"}
        second = SELECTED | {"example": "doctest:8"}
        report = self.invoke(first, second)
        self.assertIn("doctest: SKIP", report)
        self.assertEqual(
            self.events.read_text().splitlines(), ["10 2 False"] * 3 + ["10 3 True"] * 3
        )
        self.events.unlink()
        self.source(source + "quote.__defaults__ = None\n")
        report = self.invoke(second | {"adapters": ["python"]}, status=1)
        self.assertIn("case 1 python: FAIL", report)
        self.assertFalse(self.events.exists())
        self.imported.unlink()
        self.invoke(
            {"python": {"weight": 10}, "_parameters": [], "expect": 20}, status=2
        )
        self.assertFalse(self.imported.exists())

    def test_independent_expectation_and_no_observed_values_in_report(self):
        self.source(QUOTE.replace("returns(45)", 'returns("private-canary")'))
        report = self.invoke(SELECTED, status=1)
        for adapter in SELECTED["adapters"]:
            self.assertIn(f"case 1 {adapter}: FAIL", report)
        self.assertNotIn("45", report)

    def test_legacy_wire_cases_keep_doctests_without_running_decorators(self):
        report = self.invoke({"python": {"weight": 4}, "expect": 5})
        self.assertIn("doctest: PASS", report)
        self.assertEqual(self.events.read_text().splitlines(), ["3 False", "4 False"])

    def test_companion_id_and_flag_shaped_values(self):
        self.source(
            'def quote(text: str, *, title: str, show: bool = True):\n    return text + title if not show else "wrong"'
        )
        self.companion.write_text(
            json.dumps(
                {
                    "version": 1,
                    "cases": [
                        {
                            "id": "literal",
                            "name": "Flag text",
                            "inputs": {
                                "text": "--help",
                                "title": "--filter=x",
                                "show": False,
                            },
                            "expectation": {
                                "kind": "returns",
                                "value": "--help--filter=x",
                            },
                        }
                    ],
                }
            )
        )
        report = self.invoke(SELECTED | {"example": "literal"})
        self.assertIn("case 1 cli: PASS", report)
        self.assertIn("case 1 python: PASS", report)
        self.assertIn("case 1 http: PASS", report)

    def test_companion_id_colliding_with_decorator_name_never_guesses(self):
        companion_case = {
            "id": "International",
            "inputs": {"weight": 4},
            "expectation": {"kind": "returns", "value": 5},
        }
        self.companion.write_text(json.dumps({"version": 1, "cases": [companion_case]}))
        self.invoke(SELECTED, status=2)
        self.assertFalse(self.imported.exists())

    def test_malformed_companion_prevents_partial_run(self):
        for data in (b"{", b" " * 65537):
            self.companion.write_bytes(data)
            self.invoke(SELECTED, status=2)
            self.assertFalse(self.imported.exists())

    def test_invalid_selection_precedes_all_project_imports(self):
        for case in (
            {"example": "International"},
            SELECTED | {"adapters": []},
            SELECTED | {"adapters": ["cli", "cli"]},
            SELECTED | {"adapters": ["unknown"]},
            SELECTED | {"expect": 45},
            SELECTED | {"error": {}},
            SELECTED | {"http": {}},
            SELECTED | {"example": "private-canary"},
            SELECTED | {"example": "Draft"},
            SELECTED | {"example": "Invalid"},
        ):
            with self.subTest(case=case):
                report = self.invoke(SELECTED, case, status=2)
                self.assertIn("case 2", report)
                self.assertFalse(self.imported.exists())

    def test_stale_guarded_and_sensitive_references_never_import(self):
        for text in (
            QUOTE.replace("weight: float", "mass: float"),
            QUOTE.replace("def quote", '@hug.get("/quote")\ndef quote'),
            QUOTE.replace("weight: float", "weight: float, _actor: str"),
            QUOTE.replace(
                "weight: float", "weight: float, secret: str = 'private-canary'"
            ),
        ):
            with self.subTest():
                self.source(text)
                self.invoke(SELECTED, status=2)
                self.assertFalse(self.imported.exists())

    def test_required_null_round_trip_and_typed_form_values(self):
        self.source(
            """import hug
@hug.example(weight=None, international=False).named("International").returns(None)
def quote(weight: float | None, international: bool = True):
    return weight if not international else 1
"""
        )
        cases = [SELECTED | {"adapters": ["native", "browser"]}]
        _fixtures._prepare(cases, HUG, self.module, self.module.read_bytes(), "quote")
        self.assertFalse(self.imported.exists())
        for adapter in ("native", "browser"):
            self.assertIsNone(cases[0][adapter]["weight"])
            self.assertIs(cases[0][adapter]["international"], False)
        report = self.invoke(SELECTED)
        for adapter in SELECTED["adapters"]:
            self.assertIn(f"case 1 {adapter}: PASS", report)

    def test_ambiguous_cli_spelling_only_blocks_cli_reuse(self):
        self.source(
            QUOTE.replace(
                "bool = False", "bool = False, no_international: bool = False"
            )
        )
        report = self.invoke(SELECTED, status=2)
        self.assertIn("conflicting CLI flags", report)
        self.assertFalse(self.imported.exists())
        self.invoke(SELECTED | {"adapters": ["python"]})

    def test_controls_keep_boolean_values_and_omitted_defaults(self):
        self.source(
            QUOTE.replace("international=True", "international=False").replace(
                "bool = False", "bool = False, extra: int = 1"
            )
        )
        cases = [SELECTED | {"adapters": ["native", "browser"]}]
        _fixtures._prepare(cases, HUG, self.module, self.module.read_bytes(), "quote")
        self.assertFalse(self.imported.exists())
        self.assertEqual(cases[0]["browser"], {"weight": "10", "international": False})
        self.assertEqual(cases[0]["native"], cases[0]["browser"])

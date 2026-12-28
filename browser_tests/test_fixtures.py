"""Verify disposable browser cases in the selected Playwright engine."""

import importlib.util
import json
import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._browser_fixture import run

SHIPPING = Path(__file__).resolve().parents[1] / "examples" / "shipping" / "file.py"
HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")


class BrowserFixtures(unittest.TestCase):
    def interfaces(self, source, cases, presentation=None, **extra):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "file.py").write_text(source, encoding="utf-8")
            Path(root, "file.calculate_shipping.hug.json").write_text(
                json.dumps({"version": 1, "cases": cases, **extra}), encoding="utf-8"
            )
            if presentation is not None:
                Path(root, "file.hug.toml").write_text(presentation, encoding="utf-8")
            before = set(Path(root).iterdir())
            result = subprocess.run(
                [HUG, "test", "calculate_shipping", "--interfaces"],
                cwd=root,
                check=False,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(set(Path(root).iterdir()), before)
            return result

    def test_unsupported_engine_is_rejected_before_running_cases(self):
        with patch.dict(os.environ, HUG_BROWSER="not-an-engine"):
            result = self.interfaces(
                SHIPPING.read_text(encoding="utf-8"),
                [{"browser": {"weight": "10"}, "expect": 12.5}],
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("HUG_BROWSER", result.stderr)
        self.assertNotIn("not-an-engine", result.stderr)

    def test_unexpected_submission_destination_is_blocked(self):
        def demo():
            raise AssertionError("A rejected request must not call the action")

        calls = []

        def intercept(function, exercise, source):
            def request(body=None):
                calls.append(body)
                return (
                    200,
                    '<form action="/unexpected" method="post"><button>Demo</button></form>',
                )

            return exercise(request, {}, set())

        with patch("hug._browser_fixture._worker.fixture_ui", intercept):
            self.assertFalse(run(demo, {"browser": {}, "expect": "unused"}))
        self.assertEqual(calls, [None])

    def test_record_choices_keep_empty_text_and_booleans_distinct(self):
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root, "calls")
            source = f"""from dataclasses import dataclass
from pathlib import Path
from typing import Literal

@dataclass
class Parcel:
    code: Literal["", "true", "false"]
    express: bool

def calculate_shipping(parcel: Parcel):
    with Path({str(marker)!r}).open("a") as calls:
        print(parcel.code, parcel.express, sep="/", file=calls)
    return 1
"""

            def case(code, express):
                return {
                    "browser": {"parcel.code": code, "parcel.express": express},
                    "expect": 1,
                }

            result = self.interfaces(
                source,
                [case("", True), case("true", "false"), case(False, True)],
            )
            self.assertEqual(result.returncode, 1, result)
            self.assertIn("case 1 browser: PASS", result.stdout)
            self.assertIn("case 2 browser: PASS", result.stdout)
            self.assertIn("case 3 browser: FAIL", result.stderr)
            self.assertEqual(marker.read_text().splitlines(), ["/True", "true/False"])

    def test_named_nullable_examples_select_and_clear_null(self):
        result = self.interfaces(
            """import hug
@hug.example(weight=None, flag=False).named("Null").returns(1)
@hug.example(weight=0, flag=None).named("Zero").returns(2)
@hug.example().named("Default").returns(3)
def calculate_shipping(weight: int | None = 7, flag: bool | None = None):
    if weight is None and flag is False:
        return 1
    if weight == 0 and flag is None:
        return 2
    return 3 if weight == 7 and flag is None else 0
""",
            [
                {"example": name, "adapters": ["browser"]}
                for name in ("Null", "Zero", "Default")
            ],
        )
        self.assertEqual(result.returncode, 0, result)
        self.assertEqual(result.stdout.count("browser: PASS"), 3)

    def test_missing_live_null_control_never_submits_the_displayed_default(self):
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root, "called")
            result = self.interfaces(
                f"""import hug
from pathlib import Path
@hug.example(weight=None).named("Null").returns(7)
def calculate_shipping(weight: int | None = 7):
    Path({str(marker)!r}).touch()
    return weight

calculate_shipping.__annotations__["weight"] = int
""",
                [{"example": "Null", "adapters": ["browser"]}],
            )
            self.assertEqual(result.returncode, 1, result)
            self.assertIn("case 1 browser: FAIL", result.stderr)
            self.assertFalse(marker.exists())

    def test_shipping_in_disposable_processes(self):
        result = self.interfaces(
            SHIPPING.read_text(encoding="utf-8"),
            [
                {"browser": {"weight": "10"}, "expect": 12.5},
                {"browser": {"weight": "10", "international": True}, "expect": 45},
                {
                    "browser": {"weight": ""},
                    "error": {"field": "weight", "code": "required"},
                },
                {
                    "browser": {"weight": "1,25"},
                    "error": {"field": "weight", "code": "invalid_float"},
                },
            ],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for index in range(1, 5):
            self.assertIn(f"case {index} browser: PASS", result.stdout)

    @unittest.skipUnless(importlib.util.find_spec("hug_flutter"), "requires hug[app]")
    def test_documented_record_paths_distinguish_two_zone_controls(self):
        guide = (SHIPPING.parents[2] / "docs/fixtures.md").read_text(encoding="utf-8")
        section = guide.split("## Test a field inside a record")[1]
        source = section.split("```python\n")[1].split("```")[0]
        cases = json.loads(section.split("```json")[1].split("```")[0])["cases"]
        result = self.interfaces(source, cases)
        self.assertEqual(result.returncode, 0, result.stderr)
        for adapter in ("cli", "http", "browser", "native"):
            self.assertIn(f"case 1 {adapter}: PASS", result.stdout)
        for adapter in ("browser", "native"):
            self.assertIn(f"case 2 {adapter}: PASS", result.stdout)

        wrong_field = cases[1] | {
            "error": {"field": "parcel.origin.zone", "code": "required"}
        }
        result = self.interfaces(
            source,
            [cases[1], wrong_field],
            '[calculate_shipping.fields."parcel.destination.zone"]\n'
            'label = "Arrival"\nhint = "Enter a zone."\n',
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        for adapter in ("browser", "native"):
            self.assertIn(f"case 1 {adapter}: PASS", result.stdout)
            self.assertIn(f"case 2 {adapter}: FAIL", result.stderr)

    @unittest.skipUnless(importlib.util.find_spec("hug_flutter"), "requires hug[app]")
    def test_documented_cases_across_five_interfaces(self):
        guide = (SHIPPING.parents[2] / "docs/fixtures.md").read_text(encoding="utf-8")
        section = guide.split("## Check the same case across interfaces")[1]
        fixture = json.loads(section.split("```json")[1].split("```")[0])
        result = self.interfaces(
            SHIPPING.read_text(encoding="utf-8"), fixture["cases"], docs=fixture["docs"]
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("docs: PASS", result.stdout)
        for adapter in ("python", "cli", "http", "browser", "native"):
            self.assertIn(f"case 1 {adapter}: PASS", result.stdout)
        for adapter in ("browser", "native"):
            self.assertIn(f"case 2 {adapter}: PASS", result.stdout)

    def test_replay_positional_only_doctest_on_the_generated_controls(self):
        source = '''def calculate_shipping(weight: int, base: int = 2, /, *, rush: bool = False):
    """Calculate postage.
    >>> calculate_shipping(10, 3, rush=True)
    31
    """
    return weight * base + rush
'''
        adapters = ["browser"]
        if importlib.util.find_spec("hug_flutter"):
            adapters.append("native")
        result = self.interfaces(
            source, [{"example": "doctest:3", "adapters": adapters}]
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for adapter in adapters:
            self.assertIn(f"case 1 {adapter}: PASS", result.stdout)

    def test_presentation_and_stale_field_match_the_real_form(self):
        cases = [
            {"browser": {"weight": "10", "international": True}, "expect": 45},
            {
                "browser": {"weight": ""},
                "error": {"field": "weight", "code": "required"},
            },
        ]
        settings = """
[calculate_shipping]
order = ["international", "weight"]
result_label = "Quote"
button = "Get quote"

[calculate_shipping.fields.weight]
label = "Weight (kg)"
hint = "Include packaging."
"""
        result = self.interfaces(SHIPPING.read_text(encoding="utf-8"), cases, settings)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("case 2 browser: PASS", result.stdout)
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root, "called")
            source = f"""from pathlib import Path
def calculate_shipping(weight: float, international: bool = False):
    Path({str(marker)!r}).touch()
    return 45
"""
            result = self.interfaces(
                source, cases[:1], settings.replace("fields.weight", "fields.old")
            )
            self.assertEqual(result.returncode, 1, result)
            self.assertIn("case 1 browser: FAIL", result.stderr)
            self.assertIn(
                "hug inspect file.py:calculate_shipping --presentation", result.stderr
            )
            self.assertFalse(marker.exists())

    def test_mismatch_reports_only_case(self):
        result = self.interfaces(
            'def calculate_shipping(note: str): return "private-result-" + note',
            [{"browser": {"note": "private-input"}, "expect": "private-expected"}],
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("case 1 browser: FAIL", result.stderr)
        self.assertNotIn("private-", result.stderr + result.stdout)

    def test_async_handler_only_runs_once_for_valid_submission(self):
        calls = []

        async def quote(weight: float, international: bool = True):
            calls.append((weight, international))
            return "<Local & regional>"

        self.assertTrue(
            run(
                quote,
                {
                    "browser": {"weight": "1", "international": False},
                    "expect": "<Local & regional>",
                },
            )
        )
        self.assertTrue(
            run(
                quote,
                {
                    "browser": {"weight": ""},
                    "error": {"field": "weight", "code": "required"},
                },
            )
        )
        self.assertEqual(calls, [(1.0, False)])

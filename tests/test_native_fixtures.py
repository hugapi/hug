"""Run explicitly selected desktop cases through the installed CLI, including without Flutter."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_runtime import FIXTURE, HUG

HAS_FLUTTER = importlib.util.find_spec("hug_flutter") is not None


class NativeFixtures(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.marker = self.root / "imported"
        self.probe = f'''from pathlib import Path
Path({str(self.marker)!r}).touch()

def calculate_shipping(weight: float):
    """
    >>> calculate_shipping(10)
    12.5
    """
    return weight * 1.25
'''

    def exercise(self, source, *cases, status=0):
        (self.root / "file.py").write_text(source, encoding="utf-8")
        (self.root / "file.calculate_shipping.hug.json").write_text(
            json.dumps({"version": 1, "cases": cases}), encoding="utf-8"
        )
        result = subprocess.run(
            [HUG, "test", "calculate_shipping", "--interfaces"],
            cwd=self.root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, SECRET_FIXTURE_ENV="private-env"
            ),
            capture_output=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )
        self.assertNotIn("private-", result.stdout + result.stderr)
        self.assertEqual(result.returncode, status, result)
        return result

    def test_invalid_native_case_blocks_every_import(self):
        valid = {"python": {"weight": 10}, "expect": 12.5}
        for case in (
            {"native": {"_actor": "private-input"}, "expect": 1},
            {"native": {"weight": 10}, "expect": 1},
            {"native": {"a._b": "10"}, "expect": 1},
            {"native": {"a..b": "10"}, "expect": 1},
            {"native": {"weight": "10"}, "expect": [1]},
            {"native": {}, "error": {"field": "weight"}},
        ):
            with self.subTest(case=case):
                result = self.exercise(self.probe, valid, case, status=2)
                self.assertIn("case 2", result.stderr)
                self.assertFalse(self.marker.exists())

    @unittest.skipIf(HAS_FLUTTER, "requires the base installation without Flutter")
    def test_missing_renderer_stops_before_doctest_or_other_adapters(self):
        result = self.exercise(
            self.probe,
            {"python": {"weight": 10}, "expect": 12.5},
            {"native": {"weight": "10"}, "expect": 12.5},
            status=2,
        )
        self.assertIn("hug[app]", result.stderr)
        self.assertNotIn(": PASS", result.stdout)
        self.assertFalse(self.marker.exists())

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_bridge_ready_before_module_import(self):
        source = """import os
import sys
assert "hug_flutter.runtime" in sys.modules and "PySide6" not in sys.modules
assert not {"DISPLAY", "WAYLAND_DISPLAY", "QT_QPA_PLATFORM"} & os.environ.keys()

def calculate_shipping(weight: float):
    return 1.25 * weight
"""
        from hug import _fixtures

        with patch.dict(
            os.environ,
            DISPLAY=":99999",
            WAYLAND_DISPLAY="private-stale-display",
            QT_QPA_PLATFORM="private-missing-platform",
            QT_FATAL_WARNINGS="1",
        ):
            child = _fixtures._process(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-m",
                    "hug._fixtures",
                    "native",
                    "calculate_shipping",
                ],
                "native",
                source.encode(),
                json.dumps({"native": {"weight": "10"}, "expect": 12.5}),
            )
            self.assertEqual(child.returncode, 0, child)

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_mismatched_bridge_exits_cleanly_in_probe_and_case_before_import(self):
        from hug import _fixtures

        # Simulate a protocol mismatch in disposable children only.
        disable = "import hug_flutter; hug_flutter.PROTOCOL_TAG = 'stale'; "
        process = _fixtures._process
        statuses = []

        def with_stale_bridge(cmd, adapter):
            child = process([*cmd[:-1], disable + cmd[-1]], adapter)
            statuses.append(child.returncode)
            return child

        with patch.object(_fixtures, "_process", with_stale_bridge):
            self.assertFalse(_fixtures._ready("native"))
        self.assertEqual(statuses, [2])
        exercise = (
            "from hug._fixtures import _exercise; "
            "_exercise('native', 'calculate_shipping', {'native': {'weight': '10'}, 'expect': 12.5})"
        )
        child = process(
            [sys.executable, "-I", "-B", "-c", disable + exercise],
            "native",
            self.probe.encode(),
        )
        self.assertEqual(child.returncode, 2, child)
        self.assertFalse(self.marker.exists())

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_shipping_checkbox_and_express_choice(self):
        domestic = {"native": {"weight": "10"}, "expect": 12.5}
        abroad = {"weight": "10", "international": True}
        result = self.exercise(
            FIXTURE.read_text(encoding="utf-8"),
            domestic,
            {"native": abroad, "expect": 45},
            {"native": {"weight": "0", "international": False}, "expect": 0},
        )
        for index in range(1, 4):
            self.assertIn(f"case {index} native: PASS", result.stdout)
        result = self.exercise(
            (FIXTURE.parents[1] / "express/file.py").read_text(encoding="utf-8"),
            domestic,
            {"native": {**abroad, "speed": "express"}, "expect": 53},
        )
        self.assertIn("case 1 native: PASS", result.stdout)
        self.assertIn("case 2 native: PASS", result.stdout)

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_replace_and_clear_nonempty_defaults_after_load(self):
        source = r"""def calculate_shipping(international: bool = False,
                       city: str = "Paris", notes: str = "Fragile\nKeep dry"):
    return city + "|" + notes
"""
        (self.root / "file.hug.toml").write_text(
            "[calculate_shipping.fields.notes]\nrows = 3\n", encoding="utf-8"
        )
        result = self.exercise(
            source,
            {"native": {}, "expect": "Paris|Fragile\nKeep dry"},
            {
                "native": {"city": "Montréal", "notes": "Handle\nwith care"},
                "expect": "Montréal|Handle\nwith care",
            },
            {"native": {"city": "", "notes": ""}, "expect": "|"},
        )
        for index in range(1, 4):
            self.assertIn(f"case {index} native: PASS", result.stdout)

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_reordered_text_area_preserves_tsv_and_exact_result(self):
        source = r"""def calculate_shipping(rows: str, header: bool = False):
    prefix = "Package\tCost\r\n" if header else ""
    return prefix + rows.replace("\n", "\r\n")
"""
        presentation = self.root / "file.hug.toml"
        presentation.write_text(
            """[calculate_shipping]
order = ["header", "rows"]
button = "Quote & export"
result_label = "Quoted rows"
wrap_result = false

[calculate_shipping.fields.rows]
label = "Packages & costs"
rows = 5
""",
            encoding="utf-8",
        )
        values = {"header": True, "rows": "0007\t12\u00a0€\n\t9\n"}
        expected = "Package\tCost\r\n0007\t12\u00a0€\r\n\t9\r\n"
        result = self.exercise(
            source,
            {"native": values, "expect": expected},
            {"native": values, "expect": expected.replace("\r\n", "\n")},
            {"native": values, "expect": expected.replace("\u00a0", " ")},
            status=1,
        )
        self.assertIn("case 1 native: PASS", result.stdout)
        self.assertIn("case 2 native: FAIL", result.stderr)
        self.assertIn("case 3 native: FAIL", result.stderr)

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_stale_presentation_refuses_before_submission(self):
        source = f"""from pathlib import Path

def calculate_shipping(weight: float):
    Path({str(self.marker)!r}).touch()
    return weight
"""
        (self.root / "file.hug.toml").write_text(
            '[calculate_shipping.fields.mass]\nlabel = "private-label"\n',
            encoding="utf-8",
        )
        result = self.exercise(
            source, {"native": {"weight": "10"}, "expect": 10}, status=1
        )
        self.assertIn("case 1 native: FAIL", result.stderr)
        self.assertFalse(self.marker.exists())

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_nullable_input_and_result_are_distinct_from_empty_text(self):
        source = "def calculate_shipping(result: str | None = None): return result\n"
        result = self.exercise(
            source,
            {"native": {}, "expect": None},
            {"native": {"result": ""}, "expect": ""},
            {"native": {"result": "café 📦"}, "expect": "café 📦"},
        )
        for index in range(1, 4):
            self.assertIn(f"case {index} native: PASS", result.stdout)

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_binding_errors_never_invoke_and_app_correction_runs_once(self):
        calls = self.root / "calls"
        source = f"""from pathlib import Path
import hug

def calculate_shipping(weight: float):
    with Path({str(calls)!r}).open("a") as log:
        print(weight, file=log)
    raise hug.InputError("weight", "private-correction")
"""

        def correction(value, code):
            return {
                "native": {"weight": value},
                "error": {"field": "weight", "code": code},
            }

        result = self.exercise(
            source,
            correction("", "required"),
            correction("private-input", "invalid_float"),
            correction("-1", "input_error"),
        )
        for index in range(1, 4):
            self.assertIn(f"case {index} native: PASS", result.stdout)
        self.assertEqual(calls.read_text().splitlines(), ["-1.0"])

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_match_exact_error_and_scalar_type(self):
        source = "def calculate_shipping(weight: float): return weight > 0\n"
        invalid = {"weight": "private-input"}
        valid = {"weight": "1"}
        result = self.exercise(
            source,
            {"native": invalid, "error": {"field": "cost", "code": "invalid_float"}},
            {"native": invalid, "error": {"field": "weight", "code": "required"}},
            {"native": valid, "expect": 1},
            {"native": valid, "expect": True},
            status=1,
        )
        for index in range(1, 4):
            self.assertIn(f"case {index} native: FAIL", result.stderr)
        self.assertIn("case 4 native: PASS", result.stdout)

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_missing_choice_and_unknown_control_never_submit(self):
        source = f"""from pathlib import Path
from typing import Literal

def calculate_shipping(speed: Literal["standard", "express"]):
    Path({str(self.marker)!r}).touch()
    return 1
"""
        result = self.exercise(
            source,
            {"native": {}, "expect": 1},
            {"native": {"speed": "private-invalid"}, "expect": 1},
            {"native": {"speed": "express", "unknown": "private-input"}, "expect": 1},
            status=1,
        )
        self.assertFalse(self.marker.exists())
        for index in range(1, 4):
            self.assertIn(f"case {index} native: FAIL", result.stderr)

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_async_submission_yields_to_the_worker(self):
        source = """import asyncio
import sys

# The async bridge must finish submission even with infrequent GIL switches.
sys.setswitchinterval(0.05)

async def calculate_shipping(weight: float):
    await asyncio.sleep(0.025)
    return weight * 1.25
"""
        self.exercise(source, {"native": {"weight": "10"}, "expect": 12.5})

    @unittest.skipUnless(HAS_FLUTTER, "requires hug[app]")
    def test_fresh_workspaces_and_private_mismatch(self):
        source = """import os
from pathlib import Path

async def calculate_shipping(note: str):
    assert "SECRET_FIXTURE_ENV" not in os.environ
    assert not Path("used").exists()
    Path("used").touch()
    return "private-result-" + note
"""
        values = {"note": "private-café 📦"}
        correct = {
            "python": values,
            "native": values,
            "expect": "private-result-private-café 📦",
        }
        result = self.exercise(
            source,
            correct,
            {"native": values, "expect": "private-expected"},
            correct,
            status=1,
        )
        self.assertIn("case 1 python: PASS", result.stdout)
        self.assertIn("case 1 native: PASS", result.stdout, result.stderr)
        self.assertIn("case 2 native: FAIL", result.stderr)
        self.assertIn("case 3 native: PASS", result.stdout)
        self.assertIn("hug test file.py:calculate_shipping --interfaces", result.stderr)
        self.assertFalse((self.root / "used").exists())

"""Explicit interface cases run through fresh installed processes."""

import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

from hug import _worker

HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
SHIPPING = Path(__file__).resolve().parents[1] / "examples/shipping"


class Fixtures(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="fixture project ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.file = self.root / "file.py"
        self.sidecar = self.root / "file.quote.hug.json"

    def invoke(self, *args, status=0):
        result = subprocess.run(
            [HUG, "test", *args],
            cwd=self.root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, SECRET_FIXTURE_ENV="private"
            ),
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=30,
        )
        self.assertEqual(result.returncode, status, result)
        return result

    def configure(self, *cases, **extra):
        fixture = {"version": 1, "cases": cases, **extra}
        self.sidecar.write_text(json.dumps(fixture), encoding="utf-8")

    def test_shipping_and_unchanged_default_command(self):
        shutil.copy(SHIPPING / "file.py", self.root)
        shutil.copy(SHIPPING / "file.calculate_shipping.hug.json", self.root)
        before = {path: path.read_bytes() for path in self.root.iterdir()}
        plain = self.invoke("calculate_shipping", status=2)
        self.assertIn("no runnable examples", plain.stderr)
        result = self.invoke("calculate_shipping", "--interfaces")
        self.assertIn("doctest: SKIP", result.stdout)
        self.assertIn("browser: SKIP", result.stdout)
        self.assertIn("docs: PASS", result.stdout)
        for case in (1, 2, 3):
            for adapter in ("python", "cli", "http"):
                self.assertIn(f"case {case} {adapter}: PASS", result.stdout)
        self.assertIn("case 4 python: SKIP", result.stdout)
        self.assertIn("case 4 cli: PASS", result.stdout)
        self.assertIn("case 4 http: PASS", result.stdout)
        self.assertEqual(
            before, {path: path.read_bytes() for path in self.root.iterdir()}
        )

    def test_invalid_configuration_never_imports_the_module(self):
        marker = self.root / "imported"
        self.file.write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).touch()\ndef quote(): return 1\n",
            encoding="utf-8",
        )
        missing = self.invoke("quote", "--interfaces", status=2)
        self.assertIn(self.sidecar.name, missing.stderr)
        valid = {"python": {}, "expect": 1}
        for cases in (
            [],
            [valid, {"cli": []}],
            [{"browser": {"_actor": "Ada"}, "expect": 1}],
            [{"expect": 1}],
            [{"http": "https://example.org", "expect": 1}],
            [{"python": {}, "error": {"field": "x", "code": "invalid"}}],
        ):
            with self.subTest(cases=cases):
                self.configure(*cases)
                result = self.invoke("quote", "--interfaces", status=2)
                self.assertIn(self.sidecar.name, result.stderr)
        self.sidecar.write_text('{"version":1,"cases":[],"cases":[]}', encoding="utf-8")
        self.assertIn(
            "Duplicate", self.invoke("quote", "--interfaces", status=2).stderr
        )
        self.assertFalse(marker.exists())

    def test_fresh_resources_per_adapter_and_case(self):
        self.file.write_text(
            '''import os
from pathlib import Path
def quote():
    """Return a constant.

    >>> quote()
    42
    """
    if "SECRET_FIXTURE_ENV" in os.environ or Path("used").exists():
        raise RuntimeError("not isolated")
    Path("used").touch()
    return 42
''',
            encoding="utf-8",
        )
        case = {"python": {}, "cli": [], "http": {}, "expect": 42}
        self.configure(case, case)
        report = self.invoke("quote", "--interfaces")
        self.assertEqual(report.stdout.count(": PASS"), 7)
        self.assertIn("doctest: PASS", report.stdout)
        self.assertFalse((self.root / "used").exists())

    def test_mismatch_reports_reproduction_without_input_or_result(self):
        self.file.write_text(
            "async def quote(value: str): return True\n", encoding="utf-8"
        )
        self.configure(
            {
                "python": {"value": "private"},
                "http": {"value": "private"},
                "cli": ["private"],
                "expect": 1,
            },
            {"http": {"value": "private"}, "expect": True},
            docs="missing documentation",
        )
        report = self.invoke("quote", "--interfaces", status=1)
        self.assertIn("docs: FAIL", report.stderr)
        for adapter in ("python", "cli", "http"):
            self.assertIn(f"case 1 {adapter}: FAIL", report.stderr)
        self.assertIn("case 2 http: PASS", report.stdout)
        self.assertIn("hug test file.py:quote --interfaces", report.stderr)
        self.assertNotIn("private", report.stdout + report.stderr)

    def test_a_failed_doctest_is_still_a_failure(self):
        self.file.write_text(
            '''def quote():
    """
    >>> quote()
    0
    """
    return 1
''',
            encoding="utf-8",
        )
        self.configure({"python": {}, "expect": 1})
        result = self.invoke("quote", "--interfaces", status=1)
        self.assertIn("doctest: FAIL", result.stderr)
        self.assertIn("case 1 python: PASS", result.stdout)

    def test_http_binding_failure_does_not_call_the_handler(self):
        calls = []

        def quote(weight: float) -> float:
            calls.append(weight)
            return weight * 1.25

        status, media, body = _worker.fixture_http(quote, '{"weight":"two"}')
        self.assertEqual((status, media), (400, "application/json"))
        self.assertEqual(json.loads(body)["errors"][0]["code"], "invalid_float")
        self.assertEqual(calls, [])
        status, media, body = _worker.fixture_http(quote, '{"weight":10}')
        self.assertEqual(
            (status, media, json.loads(body)), (200, "application/json", 12.5)
        )
        self.assertEqual(calls, [10.0])

"""Replay assertions from source and companions using the installed worker."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug import _worker
from test_fixture_sessions import ALL, EXTERNAL, FLUTTER, SEVEN, SHIPPING
from test_runtime import HUG


class DirectExamples(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.events = self.root / "events"
        self.source = self.root / "file.py"
        self.companion = self.root / "file.quote.examples.json"
        self.sidecar = self.root / "file.quote.hug.json"
        self.prefix = f"""import hug
from pathlib import Path
def record(event):
    with Path({str(self.events)!r}).open("a") as log:
        print(event, file=log)
record("import")
"""
        self.source.write_text(self.prefix + SHIPPING, encoding="utf-8")

    def invoke(self, selection, mode="json", status=0, metadata=None):
        proc = subprocess.run(
            [
                sys.executable,
                "-IB",
                "-m",
                "hug._fixture_examples",
                str(self.source),
                "quote",
                str(HUG),
                f"{_worker._VERSION}+protocol.{_worker._PROTOCOL}",
                json.dumps(metadata or {}),
                selection,
                mode,
            ],
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            encoding="utf-8",
            timeout=90,
        )
        self.assertEqual(proc.returncode, status, proc)
        for secret in ("CANARY", "International", "bücher", "xn--", "Traceback"):
            self.assertNotIn(secret, proc.stdout + proc.stderr)
        if mode == "text":
            return proc.stdout + proc.stderr
        self.assertEqual(proc.stderr, "")
        return json.loads(proc.stdout)

    def test_cli_plans_without_import_then_executes_selected_examples(self):
        def invoke(*args):
            result = subprocess.run(
                [
                    HUG,
                    "test",
                    "file.py:quote",
                    "--interfaces",
                    "--examples",
                    "cli,http",
                    *args,
                ],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result)
            return json.loads(result.stdout)

        plan = invoke("--plan")
        self.assertFalse(plan["executed"])
        self.assertEqual(plan, invoke("--plan", "--json"))
        self.assertEqual(plan, invoke("--json", "--plan"))
        self.assertFalse(self.events.exists())
        self.assertTrue(invoke("--json"))
        self.assertTrue(self.events.exists())

    def test_only_return_assertions_and_selected_adapters(self):
        self.source.write_text(
            self.prefix
            + '''
@hug.example(weight=1).returns(2)
@hug.example(weight=2)
@hug.example(weight=-1).raises(ValueError)
def quote(weight: int):
    """Double.
    >>> quote(4)
    8
    """
    record(weight)
    return 2 * weight
'''
        )
        self.companion.write_text(
            json.dumps(
                {
                    "version": 1,
                    "cases": [
                        {
                            "id": "CANARY",
                            "inputs": {"weight": 3},
                            "expectation": {"kind": "returns", "value": 6},
                        }
                    ],
                }
            )
        )
        self.sidecar.write_text("deliberately invalid")
        plan = self.invoke("cli,http", "plan")
        self.assertFalse(plan["executed"])
        self.assertEqual(plan["excluded"], 3)
        self.assertEqual(
            [c["source"] for c in plan["cases"]], ["decorator", "companion"]
        )
        self.assertFalse(self.events.exists())
        result = self.invoke("cli,http")
        self.assertEqual(result["revision"], plan["revision"])
        self.assertEqual(result["counts"], {"passed": 4})
        self.assertEqual(result["excluded"], 3)
        self.assertEqual(
            self.events.read_text().splitlines(),
            ["import", "1"] * 2 + ["import", "3"] * 2,
        )
        self.assertEqual(self.sidecar.read_text(), "deliberately invalid")

    def test_static_rejections_before_import(self):
        for selection in ("python,python", "cli,", "all,http", "CANARY"):
            self.assertEqual(self.invoke(selection, status=2)["status"], "not_executed")
        self.companion.write_text('{"version":1,"cases":[{"id":"CANARY"}]}')
        self.assertEqual(self.invoke("python", "plan", 2)["status"], "not_executed")
        self.invoke("python", "text", 2)
        self.companion.unlink()
        for body in (
            '@hug.example(password="CANARY").returns(1)\ndef quote(password: str): return 1',
            "@hug.example(weight=1)\ndef quote(weight: int): return weight",
            "@hug.example(weight=1).returns(1)\ndef quote(mass: int): return mass",
        ):
            self.source.write_text(self.prefix + body)
            self.assertEqual(self.invoke("python", status=2)["status"], "not_executed")
            self.invoke("python", "text", 2)
        self.assertFalse(self.events.exists())

    def test_nonnullable_null_stops_even_a_valid_first_case(self):
        self.source.write_text(
            self.prefix
            + """@hug.example(weight=1).returns(1)
@hug.example(weight=None).returns(0)
def quote(weight: int = 7):
    return weight or 0
"""
        )
        for mode in ("plan", "json"):
            result = self.invoke("all", mode, status=2)
            self.assertEqual(result["status"], "not_executed")
            self.assertEqual(result["checks"], [])
        self.assertFalse(self.events.exists())

    def test_failure_reproduces_only_selected_adapters_and_never_updates_source(self):
        original = self.prefix + SHIPPING
        edited = original.replace("4.50", "5.00")
        self.source.write_text(edited)
        report = self.invoke("http", "text", 1)
        self.assertIn("1 passed, 1 failed", report)
        self.assertIn("--interfaces --examples http", report)
        self.assertEqual(self.source.read_text(), edited)
        self.source.write_text(original)
        self.assertEqual(self.invoke("http")["counts"], {"passed": 2})
        self.assertEqual(self.events.read_text().splitlines(), ["import", "call"] * 4)

    def test_stub_only_companion_and_stale_signature(self):
        self.source.write_text(self.prefix + "def quote(weight): return weight * 2")
        stub = self.source.with_suffix(".pyi")
        stub.write_text("def quote(weight: int) -> int: ...")
        self.companion.write_text(
            json.dumps(
                {
                    "version": 1,
                    "cases": [
                        {
                            "id": "small",
                            "inputs": {"weight": 3},
                            "expectation": {"kind": "returns", "value": 6},
                        }
                    ],
                }
            )
        )
        self.assertEqual(self.invoke("python,cli,http")["counts"], {"passed": 3})
        self.events.unlink()
        stub.write_text("def quote(mass: int) -> int: ...")
        self.invoke("python", status=2)
        self.assertFalse(self.events.exists())

    def test_script_dependency_blocks_all(self):
        result = self.invoke(
            "all",
            status=2,
            metadata={
                "requires_python": None,
                "dependencies": ["CANARY-nonexistent-for-fixture"],
            },
        )
        self.assertEqual(result["status"], "missing_dependency")
        self.assertEqual(result["counts"], {"not_executed": 14})
        self.assertFalse(self.events.exists())

    @unittest.skipIf(FLUTTER, "needs installation without Flutter")
    def test_missing_adapter_blocks_all(self):
        result = self.invoke("python,flutter", status=2)
        self.assertEqual(result["counts"], {"missing_dependency": 2, "not_executed": 2})
        self.assertFalse(self.events.exists())

    @unittest.skipUnless(ALL, "requires curses, hug[app] and hug[mcp-sdk]")
    def test_shipping_and_installed_idna_regression_and_recovery(self):
        for source, before, after, size in (
            (SHIPPING, "weight *", "1 + weight *", 2),
            (EXTERNAL, "return idna", 'return "CANARY" + idna', 1),
        ):
            original = self.prefix + source
            self.source.write_text(original, encoding="utf-8")
            plan = self.invoke("all", "plan")
            self.assertFalse(self.events.exists())
            for body, code in (
                (original, 0),
                (original.replace(before, after), 1),
                (original, 0),
            ):
                self.source.write_text(body, encoding="utf-8")
                result = self.invoke("all", status=code)
                self.assertEqual(result["revision"] == plan["revision"], code == 0)
                self.assertEqual(
                    result["counts"], {"failed" if code else "passed": size * 7}
                )
                self.assertCountEqual(
                    [row["adapter"] for row in result["checks"]], SEVEN * size
                )
                self.assertEqual(
                    self.events.read_text().splitlines(), ["import", "call"] * size * 7
                )
                self.events.unlink()
                self.assertEqual(self.source.read_text(encoding="utf-8"), body)
                self.assertFalse(self.sidecar.exists())
                self.assertFalse(self.companion.exists())

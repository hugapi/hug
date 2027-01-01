"""Named examples through an installed Hug stdio server and the real MCP SDK."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

SDK = importlib.util.find_spec("mcp") is not None
SHIPPING = """
import hug
import os
from pathlib import Path

def _record(event):
    with Path(EVENTS).open("a") as log:
        print(event, os.getpid(), Path.cwd(), file=log)

_record("import")

@hug.example(weight=10, international=True).named("International").returns(45)
@hug.example(weight=2).named("Domestic").returns(2.5)
def quote(weight: float, international: bool = False):
    _record("call")
    print("CANARY")
    return weight * (4.50 if international else 1.25)
"""


class MCPFixture(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.events = self.root / "events"
        self.source = self.root / "file.py"
        self.source.write_text(SHIPPING.replace("EVENTS", repr(str(self.events))))
        self.fixture = self.root / "file.quote.hug.json"
        self.configure({"example": "International", "adapters": ["python", "mcp"]})

    def configure(self, *cases):
        self.fixture.write_text(json.dumps({"version": 1, "cases": cases}))

    def invoke(self, *args, status=0):
        proc = subprocess.run(
            [HUG, "test", "quote", "--interfaces", *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(proc.returncode, status, proc)
        self.assertNotIn("CANARY", proc.stdout + proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        return proc

    def review(self):
        result = self.invoke("--plan", "--json")
        self.assertFalse(self.events.exists())
        self.assertNotIn("International", result.stdout)
        plan = json.loads(result.stdout)
        self.assertFalse(plan["runtime_checked"])
        self.assertEqual(plan["cases"][0]["adapters"], ["python", "mcp"])
        return (
            "--case",
            "1",
            "--adapter",
            "mcp",
            "--review",
            plan["revision"],
            "--json",
        )

    @unittest.skipUnless(SDK, "requires MCP SDK")
    def test_mcp_receives_only_extension_selection(self):
        (self.root / "pyproject.toml").write_text(
            'private="CANARY"\n[tool.hug.extensions]\ndisabled=["Local_Demo"]'
        )
        self.source.write_text(
            self.source.read_text().replace(
                '    print("CANARY")',
                """    import tomllib
    settings = tomllib.loads(Path("pyproject.toml").read_text())
    assert settings == {"tool":{"hug":{"extensions":{"enabled":[],"disabled":["local-demo"]}}}}""",
            )
        )
        self.assertTrue(json.loads(self.invoke(*self.review()).stdout)["passed"])

    def test_plan_and_stale_review_never_import(self):
        selection = self.review()
        self.source.write_text(self.source.read_text() + "\n")
        self.invoke(*selection, status=2)
        self.assertFalse(self.events.exists())

    def test_mcp_requires_explicit_example_selection(self):
        for case in (
            {"mcp": {"weight": 2}, "expect": 2.5},
            {"example": "International", "adapters": ["mcp", "mcp"]},
        ):
            self.configure(case)
            self.invoke("--plan", status=2)
            self.invoke(status=2)
            self.assertFalse(self.events.exists())
        self.configure({"example": "International", "adapters": ["python"]})
        self.assertNotIn("mcp", self.invoke().stdout)
        self.assertEqual(len(self.events.read_text().splitlines()), 2)

    @unittest.skipIf(SDK, "requires base-only installation")
    def test_missing_sdk_blocks_whole_suite_but_not_reviewed_python(self):
        selection = self.review()
        for args in ((), selection):
            self.assertIn("hug[mcp-sdk]", self.invoke(*args, status=2).stderr)
            self.assertFalse(self.events.exists())
        python = tuple("python" if arg == "mcp" else arg for arg in selection)
        self.assertTrue(json.loads(self.invoke(*python).stdout)["passed"])

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_named_cases_use_separate_servers_and_omit_defaults(self):
        self.configure(
            {"example": "International", "adapters": ["mcp"]},
            {"example": "Domestic", "adapters": ["mcp"]},
        )
        report = self.invoke()
        self.assertEqual(report.stdout.count("mcp: PASS"), 2)
        events = [line.split(" ", 2) for line in self.events.read_text().splitlines()]
        self.assertEqual([e[0] for e in events], ["import", "call"] * 2)
        self.assertEqual(len({e[1] for e in events}), 2)
        self.assertEqual(len({e[2] for e in events}), 2)
        self.assertFalse(any(Path(e[2]).exists() for e in events))

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_rate_regression_and_reviewed_replay(self):
        original = self.source.read_text()
        self.source.write_text(original.replace("4.50", "5.00"))
        selection = self.review()
        failed = self.invoke(status=1)
        self.assertIn("case 1 python: FAIL", failed.stderr)
        self.assertIn("case 1 mcp: FAIL (MCP result differed", failed.stderr)
        self.assertFalse(json.loads(self.invoke(*selection, status=1).stdout)["passed"])
        self.assertEqual(self.events.read_text().count("call"), 3)
        self.source.write_text(original)
        self.assertIn("case 1 mcp: PASS", self.invoke().stdout)

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_server_startup_failure_does_not_fall_back_to_a_direct_call(self):
        self.configure({"example": "International", "adapters": ["mcp"]})
        self.source.write_text(
            self.source.read_text() + '\nraise RuntimeError("CANARY")\n'
        )
        self.assertIn("check MCP tool selection", self.invoke(status=1).stderr)
        self.assertEqual(len(self.events.read_text().splitlines()), 1)

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_explicit_null_is_distinct_from_omission(self):
        self.configure({"example": "Empty", "adapters": ["mcp"]})
        self.source.write_text(
            """import hug
@hug.example(weight=None).named("Empty").returns(None)
async def quote(weight: float | None = 10):
    return weight
"""
        )
        self.assertIn("case 1 mcp: PASS", self.invoke().stdout)

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_tool_error_is_never_retried_or_disclosed(self):
        self.configure({"example": "International", "adapters": ["mcp"]})
        self.source.write_text(
            self.source.read_text().replace(
                'print("CANARY")', 'raise ValueError("CANARY")'
            )
        )
        self.assertIn("MCP tool returned an error", self.invoke(status=1).stderr)
        self.assertEqual(self.events.read_text().count("call"), 1)

    def test_stub_bytes_are_reviewed(self):
        selection = self.review()
        self.source.with_suffix(".pyi").write_text(
            "def quote(weight: float, international: bool = ...) -> float: ...\n"
        )
        self.assertIn("changed", self.invoke(*selection, status=2).stderr)
        self.assertFalse(self.events.exists())

    @unittest.skipUnless(SDK, "requires hug[mcp-sdk]")
    def test_disposable_adapters_keep_the_adjacent_contract(self):
        self.source.write_text("""import hug
@hug.example(weight=2).named("Domestic").returns(4)
def quote(weight: int):
    return weight * 2
""")
        self.configure(
            {"example": "Domestic", "adapters": ["python", "cli", "http", "mcp"]}
        )
        stub = self.source.with_suffix(".pyi")
        stub.write_text("def quote(weight: int) -> str: ...\n")
        failed = self.invoke(status=1)
        self.assertIn("case 1 python: PASS", failed.stdout)
        for key in ("cli", "http", "mcp"):
            self.assertIn(f"case 1 {key}: FAIL", failed.stderr)
        stub.write_text("def quote(weight: int) -> int: ...\n")
        self.assertEqual(self.invoke().stdout.count(": PASS"), 4)

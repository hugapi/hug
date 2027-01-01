"""Installed seven-interface checks exercise sessions without rendering clients."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

SEVEN = ["python", "cli", "tui", "flutter", "flutter_web", "http", "mcp"]
SESSIONS = ["tui", "flutter", "flutter_web"]
TERMINAL = importlib.util.find_spec("curses") is not None
FLUTTER = importlib.util.find_spec("hug_flutter") is not None
ALL = TERMINAL and FLUTTER and importlib.util.find_spec("mcp") is not None

SHIPPING = """
@hug.example(weight=10, international=True).named("International").returns(45)
@hug.example(weight=2).named("Domestic").returns(2.5)
def quote(weight: float, international: bool = False):
    record("call")
    return weight * (4.50 if international else 1.25)
"""
EXTERNAL = """
import idna
@hug.example(domain="bücher.example").named("Domain").returns("xn--bcher-kva.example")
def quote(domain: str) -> str:
    record("call")
    return idna.encode(domain).decode("ascii")
"""


class SessionFixtures(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.events = self.root / "events"
        self.source = self.root / "file.py"
        self.fixture = self.root / "file.quote.hug.json"
        self.configure(SHIPPING, SEVEN, "International")

    def configure(self, source, adapters, *examples):
        self.source.write_text(
            f"""import hug
from pathlib import Path
def record(event):
    with Path({str(self.events)!r}).open("a") as log:
        print(event, file=log)
record("import")
"""
            + source,
            encoding="utf-8",
        )
        cases = [{"example": name, "adapters": adapters} for name in examples]
        self.fixture.write_text(json.dumps({"version": 1, "cases": cases}))

    def invoke(self, *options, status=0, machine=True):
        args = [HUG, "test", "quote", "--interfaces", *options]
        if machine:
            args.append("--json")
        proc = subprocess.run(
            args,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable, HUG_BROWSER="unavailable"),
            capture_output=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )
        self.assertEqual(proc.returncode, status, proc)
        for value in (
            "CANARY",
            "International",
            "bücher",
            "xn--",
            "Traceback",
            "127.0.0.1",
        ):
            self.assertNotIn(value, proc.stdout + proc.stderr)
        if machine and proc.stdout:
            self.assertEqual(proc.stderr, "")
            return json.loads(proc.stdout)
        return proc

    def test_plan_and_stale_or_undeclared_review_do_not_import(self):
        plan = self.invoke("--plan")
        self.assertFalse(plan["executed"])
        self.assertFalse(plan["runtime_checked"])
        self.assertCountEqual(plan["cases"][0]["adapters"], SEVEN)
        self.assertEqual(plan["evidence"]["flutter_web"], "flutter_web_loopback")
        self.assertNotIn("rendered_html", plan["evidence"].values())
        for key in ["native", *SESSIONS]:
            if key != "native":
                (self.root / "file.hug.toml").write_text('[quote]\ntitle = "CANARY"\n')
            result = self.invoke(
                "--case", "1", "--adapter", key, "--review", plan["revision"], status=2
            )
            self.assertEqual(result.stdout, "")
        self.assertFalse(self.events.exists())

    def test_raw_form_null_is_rejected_before_import(self):
        for key in SESSIONS:
            self.fixture.write_text(
                json.dumps({"version": 1, "cases": [{key: {}, "expect": 0}]})
            )
            self.assertEqual(self.invoke(status=2)["status"], "not_executed")
        for key in ("native", "browser"):
            case = {key: {"weight": None}, "expect": 0}
            self.fixture.write_text(json.dumps({"version": 1, "cases": [case]}))
            self.assertEqual(self.invoke(status=2)["status"], "not_executed")
        self.assertFalse(self.events.exists())

    @unittest.skipUnless(ALL, "requires curses, hug[app] and hug[mcp-sdk]")
    def test_named_null_and_omission_use_distinct_session_values(self):
        self.configure(
            """
@hug.example(weight=None).named("Null").returns(-1)
@hug.example().named("Default").returns(7)
def quote(weight: int | None = 7):
    record(weight)
    return -1 if weight is None else weight
""",
            [*SEVEN, "native"],
            "Null",
            "Default",
        )
        plan = self.invoke("--plan")
        self.assertFalse(self.events.exists())
        report = self.invoke()
        self.assertEqual(report["revision"], plan["revision"])
        self.assertEqual(report["counts"]["passed"], 16)
        self.assertCountEqual(
            self.events.read_text().splitlines(), ["import"] * 16 + ["None", "7"] * 8
        )

    @unittest.skipUnless(TERMINAL, "requires Python curses")
    def test_terminal_review_ignores_other_runtimes_and_submits_once(self):
        plan = self.invoke("--plan")
        row = self.invoke(
            "--case", "1", "--adapter", "tui", "--review", plan["revision"]
        )
        self.assertTrue(row["passed"])
        self.assertEqual(self.events.read_text().splitlines(), ["import", "call"])

    def test_script_requirements_block_json_before_adapter_startup(self):
        self.source.write_text(
            '# /// script\n# dependencies = ["CANARY-nonexistent-for-fixture"]\n# ///\n'
            + self.source.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        plan = self.invoke("--plan")
        report = self.invoke(status=2)
        self.assertEqual(report["revision"], plan["revision"])
        self.assertEqual(report["status"], "missing_dependency")
        self.assertEqual(report["counts"]["not_executed"], 7)
        self.assertFalse(self.events.exists())

    @unittest.skipIf(FLUTTER, "requires installation without hug[app]")
    def test_dependency_blocks_whole_suite(self):
        self.configure(SHIPPING, ["python", "flutter", "flutter_web"], "Domestic")
        report = self.invoke(status=2)
        self.assertEqual(report["status"], "missing_dependency")
        self.assertEqual(report["counts"]["missing_dependency"], 2)
        self.assertEqual(report["counts"]["not_executed"], 1)
        self.assertFalse(self.events.exists())

    @unittest.skipUnless(ALL, "requires terminal, hug[app] and hug[mcp-sdk]")
    def test_shipping_and_external_package_regression_and_restoration(self):
        for source, names, before, after in (
            (SHIPPING, ["Domestic", "International"], "weight *", "1 + weight *"),
            (EXTERNAL, ["Domain"], "return idna", 'return "CANARY" + idna'),
        ):
            with self.subTest(names=names):
                self.configure(source, SEVEN, *names)
                plan = self.invoke("--plan")
                original = self.source.read_text(encoding="utf-8")
                edited = original.replace(before, after)
                for contents, code in ((original, 0), (edited, 1), (original, 0)):
                    self.events.unlink(missing_ok=True)
                    self.source.write_text(contents, encoding="utf-8")
                    report = self.invoke(status=code)
                    self.assertEqual(report["revision"] == plan["revision"], code == 0)
                    outcome = "failed" if code else "passed"
                    self.assertEqual(report["status"], outcome)
                    self.assertEqual(report["counts"][outcome], 7 * len(names))
                    for index in range(1, len(names) + 1):
                        rows = [
                            row
                            for row in report["checks"]
                            if row["case"] == index and row["status"] == outcome
                        ]
                        self.assertCountEqual([row["adapter"] for row in rows], SEVEN)
                        for row in rows:
                            self.assertEqual(
                                row["evidence"], plan["evidence"][row["adapter"]]
                            )
                    self.assertEqual(
                        self.events.read_text().splitlines(),
                        ["import", "call"] * (7 * len(names)),
                    )

    @unittest.skipUnless(TERMINAL and FLUTTER, "requires terminal and hug[app]")
    def test_text_report_identifies_session_checks_and_no_retry(self):
        self.configure(
            SHIPPING.replace("return weight *", 'raise ValueError("CANARY") #'),
            SESSIONS,
            "Domestic",
        )
        result = self.invoke(status=1, machine=False)
        self.assertIn("without rendering", result.stdout)
        for key in SESSIONS:
            self.assertIn(f"case 1 {key}: FAIL", result.stderr)
        self.assertEqual(self.events.read_text().splitlines(), ["import", "call"] * 3)

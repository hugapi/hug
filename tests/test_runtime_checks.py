"""Trusted registration diagnostics never dispatch handlers."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

TEMPLATE = """
from pathlib import Path
import hug

@hug.page("/", template="sensitive.html")
def report():
    Path("called").touch()
    return {}
"""


class RuntimeChecks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.file = self.root / "app.py"

    def check(self, *args, status=0):
        result = subprocess.run(
            [HUG, "check", "--runtime", "app.py", *args],
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            cwd=self.root,
            capture_output=True,
            check=False,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("sensitive", result.stdout + result.stderr)
        self.assertFalse((self.root / "called").exists())
        if "--json" in args:
            data = json.loads(result.stdout)
            self.assertEqual(data["evidence"], "runtime")
            return data["diagnostics"]
        return result.stderr

    def test_explicit_import_only(self):
        self.file.write_text("""
import hug
from pathlib import Path
print("sensitive")
Path("imported").touch()
def identity(request):
    Path("called").touch()
    return "user"

@hug.page("/", provide={"_actor":identity})
def home(*, _actor):
    Path("called").touch()

@hug.cli()
@hug.post("/submit")
def submit(amount:int):
    Path("called").touch()
""")
        self.assertEqual(self.check("--json", "--strict"), [])
        self.assertTrue((self.root / "imported").exists())

    def test_bad_provider_and_reserved_flag(self):
        self.file.write_text("""import hug
@hug.cli()
def show(help:bool=False): pass
@hug.get("/a", provide={"_actor":lambda: None})
def invalid(*, _actor): pass
@hug.get("/b", provide={"_missing":lambda request: None})
def absent(): pass
""")
        findings = self.check("--json", status=1)
        self.assertEqual([d["line"] for d in findings], [2, 4, 6])
        human = self.check(status=1)
        self.assertIn("--help", human)
        for item in findings:
            self.assertIn(item["code"], human)
            self.assertIn(item["correction"], human)

    def test_missing_dependency_and_import_failure(self):
        for statement in (
            "import missing_hug_test_dependency",
            'raise RuntimeError("sensitive")',
            "raise SystemExit(0)",
        ):
            self.file.write_text("import hug\n" + statement)
            (issue,) = self.check("--json", status=1)
            self.assertEqual(issue["code"], "HUG-IMPORT-001")
            self.assertEqual(issue["line"], 2)

    def test_no_registration_is_unresolved(self):
        self.file.write_text("def double(n:int): return 2*n")
        (issue,) = self.check("--json")
        self.assertEqual(issue["severity"], "unresolved")
        self.check("--strict", status=1)

    def test_missing_template_extra(self):
        self.file.write_text('import sys\nsys.modules["jinja2"] = None\n' + TEMPLATE)
        (issue,) = self.check("--strict", "--json", status=1)
        self.assertEqual(issue["code"], "HUG-PLAN-001")
        self.assertIn("Jinja2", issue["reason"])
        self.assertIn("hug[templates]", issue["correction"])
        self.assertIn(issue["correction"], self.check(status=1))

    @unittest.skipUnless(importlib.util.find_spec("jinja2"), "install hug[templates]")
    def test_installed_templates_do_not_render_or_run_the_page(self):
        self.file.write_text(TEMPLATE)
        self.assertEqual(self.check("--strict", "--json"), [])

    def test_application_import_failure_during_planning_is_not_template_advice(self):
        self.file.write_text(
            """
def problem():
    try:
        raise ImportError("sensitive credentials")
    except ImportError:
        raise ValueError("sensitive metadata") from None
"""
            + TEMPLATE.replace("def report():", 'def report(value: "problem()"):')
        )
        (issue,) = self.check("--json", status=1)
        self.assertNotIn("templates", issue["correction"])
        self.assertIn("ValueError", issue["reason"])

    def test_async_provider_planning_does_not_acquire(self):
        self.file.write_text("""
from contextlib import asynccontextmanager
from pathlib import Path
import hug

@asynccontextmanager
async def resource(request):
    Path("called").touch()
    yield 1

@hug.post("/ok", provide={"_db":resource})
async def save(*, _db): pass

@hug.post("/sync", provide={"_db":resource})
def unsupported(*, _db): pass

@hug.get("/mixed", provide={"_db":resource, "_user":lambda request: 1})
async def wrong_order(*, _db, _user): pass

async def bare(request):
    yield 1

@hug.get("/bare", provide={"_db":bare})
async def missing_wrapper(*, _db): pass
""")
        findings = self.check("--json", status=1)
        self.assertEqual([item["line"] for item in findings], [14, 17, 23])

    def test_page_cursor_record_and_sensitive_filters(self):
        self.file.write_text("""
from dataclasses import dataclass
import hug

@dataclass
class Filters:
    since: int

@hug.page("/valid")
def valid(filters: Filters): pass
@hug.page("/conflict")
def conflict(cursor: Filters): pass
@hug.page("/unsafe")
def unsafe(password: str): pass
@hug.page("/shadow")
def shadow(filter: Filters): pass
""")
        issues = self.check("--json", status=1)
        self.assertEqual([d["line"] for d in issues], [11, 13, 15])

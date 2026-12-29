"""Runtime registration locations belong to the decorator, even across modules."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

APP = """import hug
from inventory.items import items
hug.mount(items)
"""

ITEMS = """import hug
from pathlib import Path
items = hug.Group()
@items.cli("show")
def show(help: bool = False): Path("called").touch()
@items.get("/{missing}")
def invalid(): Path("called").touch()
@items.get("/other", provide={"_actor": lambda: None})
def absent(*, _actor): Path("called").touch()
"""


class GroupDiagnostics(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.root / "app.py"
        self.app.write_text(APP)
        self.items = self.root / "inventory/items.py"
        self.items.parent.mkdir()
        (self.items.parent / "__init__.py").touch()
        self.items.write_text(ITEMS)

    def runtime(self, action, *args, status=0):
        result = subprocess.run(
            [HUG, action, "--runtime", str(self.app), *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            check=False,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn(self.root.name, result.stdout + result.stderr)
        self.assertFalse((self.root / "called").exists())
        if "--json" in args:
            return json.loads(result.stdout)
        return result.stderr if action == "check" else result.stdout

    def test_checks_and_inspection_agree_on_the_declaration(self):
        findings = self.runtime("check", "--json", status=1)["diagnostics"]
        human = self.runtime("check", status=1)
        inspection = self.runtime("inspect")
        expected = [
            (4, "HUG-FLAG-001", "CLI show"),
            (6, "HUG-ROUTE-004", "GET /{missing}"),
            (8, "HUG-PLAN-001", "GET /other"),
        ]
        for item, (line, code, label) in zip(findings, expected, strict=True):
            self.assertEqual(item["file"], "inventory/items.py")
            self.assertEqual((item["line"], item["code"]), (line, code))
            self.assertIn(f"inventory/items.py:{line}:1  {code}", human)
            self.assertIn(f"{label} (inventory/items.py:{line})", inspection)

    def test_valid_group_keeps_source_paths_out_of_public_snapshot(self):
        self.items.write_text(
            ITEMS.split("@items.cli")[0]
            + """
@items.get("/items")
def read() -> int:
    Path("called").touch()
    return 1
"""
        )
        self.assertEqual(self.runtime("check", "--json")["diagnostics"], [])
        self.assertIn("GET /items (inventory/items.py:5)", self.runtime("inspect"))
        snapshot = self.runtime("inspect", "--json")
        self.assertEqual(snapshot["bindings"][0]["line"], 5)
        self.assertNotIn("items.py", json.dumps(snapshot))

    def test_conflict_names_both_local_declarations(self):
        self.app.write_text(APP + '@hug.get("/other")\ndef duplicate(): pass\n')
        (issue,) = self.runtime("check", "--json", status=1)["diagnostics"]
        self.assertEqual(issue["file"], "app.py")
        self.assertEqual(issue["related"]["file"], "inventory/items.py")
        human = self.runtime("check", status=1)
        self.assertIn("app.py:4:1  HUG-ROUTE-001", human)
        self.assertIn("Related declaration at inventory/items.py:8:1", human)

    def test_external_group_does_not_disclose_its_path(self):
        project = self.root / "project"
        project.mkdir()
        self.app = project / "app.py"
        self.app.write_text(
            "import sys\nfrom pathlib import Path\n"
            "sys.path.insert(0, str(Path(__file__).parent.parent))\n" + APP
        )
        findings = self.runtime("check", "--json", status=1)["diagnostics"]
        self.assertEqual([item["file"] for item in findings], ["<external>"] * 3)
        self.assertIn("CLI show (<external>:4)", self.runtime("inspect"))

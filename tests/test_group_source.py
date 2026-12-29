"""Groups are source evidence, never evidence of a published interface."""

import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _library, _mcp
from test_lsp import HUG


class GroupSource(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "app.py"

    def static(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON="missing", PATH=""),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertFalse((self.root / "imported").exists())
        self.assertFalse((self.root / "__pycache__").exists())
        return result.stdout

    def test_imported_and_local_group_factories_in_inspection(self):
        marker = 'from pathlib import Path\nPath("imported").touch()\n'
        (self.root / "items.py").write_text(
            marker + "import hug\nitems = hug.Group()\nother = dict()\n"
        )
        for declaration, expected in [
            ("from items import items", ["HUG-GROUP-001"]),
            ("from items import items as stock", ["HUG-GROUP-001"]),
            ("import hug\nitems = hug.Group()", []),
            ("from items import other as items", []),
            ("from items import items\nitems = dict()", []),
        ]:
            owner = "stock" if "as stock" in declaration else "items"
            self.path.write_text(
                marker
                + declaration
                + "\ndef read(): raise AssertionError\n"
                + f'{owner}.get("/x")(read)\n'
            )
            with self.subTest(declaration=declaration):
                findings = json.loads(self.static("check", "--json", "app.py"))[
                    "diagnostics"
                ]
                self.assertEqual([d["code"] for d in findings], expected)
                if expected:
                    self.assertEqual(findings[0]["severity"], "unresolved")
                    self.static("check", "--strict", "app.py", status=1)
                authored = bool(expected) or "Group()" in declaration
                for command, target in [("list", "app.py"), ("inspect", "app.py:read")]:
                    output = self.static(command, target)
                    self.assertEqual("Declared with Hug: get" in output, authored)
                    data = json.loads(self.static(command, target, "--json"))
                    symbol = data["functions"][0] if command == "list" else data
                    self.assertEqual(
                        symbol.get("authored_surfaces", []), ["get"] if authored else []
                    )

    def test_unmounted_factory_cannot_run_as_an_ordinary_target(self):
        (self.root / "items.py").write_text("import hug\nitems = hug.Group()\n")
        for declaration in (
            "from items import items",
            "import hug\nitems = hug.Group()",
        ):
            self.path.write_text(
                declaration
                + "\nfrom pathlib import Path\ndef read(): Path('ran').touch()\n"
                + 'items.get("/x")(read)\n'
            )
            for command in (["run"], ["web", "--html"]):
                with self.subTest(declaration=declaration, command=command):
                    result = subprocess.run(
                        [HUG, *command, "app.py:read"],
                        cwd=self.root,
                        env=dict(os.environ, HUG_PYTHON=sys.executable),
                        capture_output=True,
                        text=True,
                        timeout=10,
                        check=False,
                    )
                    self.assertEqual(result.returncode, 2, result)
                    self.assertIn("authored bindings", result.stderr)
                    self.assertFalse((self.root / "ran").exists())

    def test_unmounted_group_is_not_available_to_library_or_mcp_planning(self):
        self.enterContext(patch.object(sys, "path", [str(self.root), *sys.path]))
        self.addCleanup(sys.modules.pop, "group_tools", None)
        source = """import hug
from pathlib import Path
items = hug.Group()
def read() -> int:
    Path(__file__).with_name("ran").touch()
    return 1
items.get("/x")(read)
"""
        (self.root / "group_tools.py").write_text(source)
        with self.assertRaisesRegex(ValueError, "registered"):
            _library.resolve(self.root, "group_tools.read", types={})
        node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef))
        with self.assertRaisesRegex(ValueError, "authored bindings"):
            _mcp._plan(sys.modules["group_tools"], node, None)
        self.assertFalse((self.root / "ran").exists())

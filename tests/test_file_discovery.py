"""Use the published examples without importing Pillow or the target module."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_lsp import HUG

ROOT = Path(__file__).resolve().parents[1]


class FileDiscovery(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        guide = (ROOT / "docs/file-input.md").read_text(encoding="utf-8")
        self.example = guide.split("```python\n", 1)[1].split("```", 1)[0]

    def cli(self, *args, status=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON="absent", PATH=""),
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn("private-canary", result.stdout + result.stderr)
        return result.stdout

    def reference(self, module, name):
        self.cli("docs", ".", "--build", "site")
        return (self.root / "site/reference" / module / name / "index.html").read_text(
            encoding="utf-8"
        )

    def test_image_tool_exports_the_picker_without_publishing_python(self):
        for name in ("README.md", "file.py", "app.py", "file.hug.toml", "app.hug.toml"):
            shutil.copy(ROOT / "examples/image_tool" / name, self.root)
        self.cli("check", "--strict", "app.py")
        page = self.reference("app", "upload_thumbnail")
        self.assertIn("hug ui --preview app.py:upload_thumbnail</code>", page)
        self.assertIn("hug ui app.py:upload_thumbnail</code>", page)
        self.assertIn("hug[native]", page)
        self.assertIn("hug ui --web app.py:upload_thumbnail</code>", page)
        self.assertIn("local copy when you choose a file", page)
        self.assertIn("browser uploads the file and its filename only on submit", page)
        self.assertIn("Hug ignores the filename", page)
        self.assertIn("trusted code", page)
        self.assertIn("Form control", page)
        self.assertIn("image/png", page)
        for fragment in ("hug run", "--invert", "--size"):
            self.assertNotIn(fragment, page)
        site = self.root / "site"
        guide = (site / "index.html").read_text(encoding="utf-8")
        self.assertIn("hug ui --web upload_thumbnail", guide)
        self.assertIn("hug ui --web thumbnail", guide)
        self.assertIn("hug ui upload_thumbnail", guide)
        self.assertFalse(list(site.rglob("*.py")))
        self.assertFalse(list(site.rglob("*.toml")))
        text = (site / "reference/file/png_to_text/index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("hug run file.py:png_to_text --help", text)
        self.assertIn("--invert", text)
        search = (site / "_hug/index.json").read_text(encoding="utf-8")
        self.assertIn("hug ui file picker", search)

    def test_count_lines_explains_the_boundary_without_importing(self):
        (self.root / "file.py").write_text(self.example, encoding="utf-8")
        self.cli("check", "--strict", "file.py")
        listed = json.loads(self.cli("list", "--json"))["functions"][0]
        inspected = json.loads(self.cli("inspect", "count_lines", "--json"))
        self.assertEqual(listed["fields"], inspected["fields"])
        document = inspected["fields"][0]
        self.assertEqual(document["control"], "file")
        self.assertEqual(document["file"], {"accept": "text/plain", "max_bytes": 24000})
        for command in ("docs", "inspect"):
            text = self.cli(command, "count_lines")
            for detail in (
                "standalone hug ui",
                "hug ui --preview",
                "local copy when you choose a file",
                "hug ui --web",
                "browser uploads the file and its filename only on submit",
                "metadata",
                "Hug ignores the filename",
                "trusted code",
            ):
                self.assertIn(detail, text)

    def test_dynamic_limit_shows_a_correction_instead_of_a_launch_command(self):
        source = self.example.replace("24_000", 'limit("private-canary")')
        (self.root / "file.py").write_text(source, encoding="utf-8")
        report = json.loads(
            self.cli("check", "--strict", "--json", "file.py", status=1)
        )
        issue = report["diagnostics"][0]
        self.assertEqual(issue["code"], "HUG-FILE-001")
        self.assertIn(issue["correction"], self.cli("inspect", "count_lines"))
        page = self.reference("file", "count_lines")
        self.assertIn("Unresolved hug.File", page)
        self.assertNotIn("private-canary", page)
        self.assertNotIn("<code>hug ", page)

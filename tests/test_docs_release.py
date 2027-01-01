"""Check generated reference commands against their actual source project."""

import html
import os
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG

ROOT = Path(__file__).resolve().parents[1]


class ReleaseReferences(unittest.TestCase):
    def setUp(self):
        self.project = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.site = self.project / "local copy"

    def command(self, *args, source=True):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.project,
            env=dict(
                os.environ,
                HUG_PYTHON="missing-interpreter" if source else sys.executable,
            ),
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result)
        return result.stdout

    def reference(self, module, name):
        path = self.site / "reference" / module / name / "index.html"
        page = path.read_text(encoding="utf-8")
        usage = re.findall(r"<pre[^>]*><code>(hug [^<]+)</code></pre>", page)
        self.assertEqual(len(usage), 1, path)
        return page, shlex.split(html.unescape(usage[0]))

    def test_each_example_builds_its_own_site_outside_the_checkout(self):
        audit = runpy.run_path(str(ROOT / "tools/check_docs.py"))["audit"]
        for source in sorted((ROOT / "examples").iterdir()):
            if not source.is_dir() or not any(source.glob("*.py")):
                continue
            with self.subTest(example=source.name):
                project = self.project / source.name
                shutil.copytree(
                    source,
                    project,
                    ignore=shutil.ignore_patterns("__pycache__", "*.sqlite3*", "site"),
                )
                site = project / "site"
                self.command("docs", project, "--build", site)
                self.assertGreater(audit(site), 0)
                readme = source / "README.md"
                if readme.exists():
                    page = (site / "index.html").read_text(encoding="utf-8")
                    title = readme.read_text(encoding="utf-8").splitlines()[0]
                    self.assertIn(title.removeprefix("# "), html.unescape(page))

    def test_bound_action_offers_working_public_inspection_only(self):
        books = ROOT / "examples/library/books.py"
        shutil.copyfile(books, self.project / "books.py")
        self.command("docs", ".", "--build", self.site)
        for name, signature in (
            ("rename", "rename(title: str)"),
            ("book", "book(book_id: int)"),
        ):
            with self.subTest(name=name):
                page, args = self.reference("books", name)
                self.assertEqual(args, ["hug", "inspect", f"books.py:{name}"])
                self.assertEqual("hug inspect --runtime" in page, name == "book")
                for text in (
                    page,
                    self.command(*args[1:]),
                    self.command("docs", args[2]),
                ):
                    self.assertIn(signature, text)
                    self.assertIn("private inputs", text)
                    self.assertIn("access rules", text)
                    for private in ("_book_id", "_actor"):
                        self.assertNotIn(private, text)

    def test_private_file_action_does_not_recommend_an_unusable_form(self):
        (self.project / "files.py").write_text(
            """from typing import Annotated
import hug
raise AssertionError("do not import")

def attach(data: Annotated[bytes, hug.File(max_bytes=64)], *, _owner): pass
""",
            encoding="utf-8",
        )
        self.command("docs", ".", "--build", self.site)
        page, args = self.reference("files", "attach")
        self.assertEqual(args, ["hug", "inspect", "files.py:attach"])
        for text in (page, self.command(*args[1:]), self.command("docs", args[2])):
            self.assertIn("private inputs", text)
            self.assertNotIn("hug ui", text)
            self.assertNotIn("_owner", text)

    def test_bundled_references_use_source_inspection_for_bindings_and_unresolved_types(
        self,
    ):
        self.command("docs", "--manual", "--build", self.site)
        # Only run the two known shipping help examples. Check the generated
        # commands against the exact allowlist before invoking the installed CLI.
        for module, name, static in (
            ("examples/shipping/file", "calculate_shipping", False),
            ("examples/express/file", "calculate_shipping", False),
            ("examples/timer/timer", "seconds", True),
            ("python/_hug_dev/docs", "build", True),
        ):
            with self.subTest(module=module):
                page, args = self.reference(module, name)
                target = f"{module}.py:{name}"
                expected = (
                    ["hug", "inspect", target]
                    if static
                    else ["hug", "run", target, "--help"]
                )
                self.assertEqual(args, expected)
                self.assertEqual("Python binding" in page, static)
                module_file = self.project / f"{module}.py"
                module_file.parent.mkdir(parents=True, exist_ok=True)
                module_file.write_bytes((ROOT / f"{module}.py").read_bytes())
                self.assertIn(name, self.command(*args[1:], source=static))

    def test_registered_function_in_a_path_with_spaces_does_not_suggest_temporary_flags(
        self,
    ):
        (self.project / "desk app.py").write_text(
            """import hug
from pathlib import Path
Path("imported").touch()

def quote(weight: float = 2.0): raise AssertionError

hug.get("/quote")(quote)
""",
            encoding="utf-8",
        )
        self.command("docs", ".", "--build", self.site)
        page, args = self.reference("desk app", "quote")
        self.assertEqual(args, ["hug", "inspect", "desk app.py:quote"])
        self.assertIn("hug inspect --runtime", page)
        self.assertNotIn("--weight", page)
        self.assertIn("weight", self.command(*args[1:]))
        self.assertFalse((self.project / "imported").exists())

    def test_registered_file_inputs_get_a_correction_without_temporary_commands(self):
        (self.project / "desk app.py").write_text(
            """import hug
from pathlib import Path
from typing import Annotated
Path("imported").touch()

@hug.post("/upload")
def upload(data: Annotated[bytes, hug.File(max_bytes=100)]): return len(data)

def replace(data: Annotated[bytes, hug.File(max_bytes=100)]): return len(data)
hug.post("/replace")(replace)
""",
            encoding="utf-8",
        )
        self.command("docs", ".", "--build", self.site)
        for name in ("upload", "replace"):
            path = self.site / "reference" / "desk app" / name / "index.html"
            page = path.read_text(encoding="utf-8")
            self.assertIn("only on an unregistered function", page)
            self.assertNotIn("<code>hug ", page)
            self.assertNotIn("Run from the project", page)
            self.assertIn("unresolved", self.command("inspect", f"desk app.py:{name}"))
        self.assertFalse((self.project / "imported").exists())

    def test_shell_punctuation_in_source_paths_prevents_export(self):
        (self.project / "desk;$name.py").write_text(
            "def quote(weight: float): return weight\n", encoding="utf-8"
        )
        result = subprocess.run(
            [HUG, "docs", ".", "--build", self.site],
            cwd=self.project,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unsupported module path", result.stderr)
        self.assertFalse(self.site.exists())

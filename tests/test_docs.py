"""A complete export must work from disk without project imports or downloads."""

import json
import os
import subprocess
import sysconfig
import tempfile
import unittest
from pathlib import Path

SOURCE = '''from pathlib import Path
Path("imported").touch()
import missing_package

@unknown
def calculate_shipping(weight: float, international: bool = False, _key="secret-marker"):
    """Calculate **shipping**.

    Weights are in kilograms.

    ```pycon
    >>> calculate_shipping(10)
    12.5
    ```
    """
    print("hidden-body")

def _private(): pass
'''


class DocumentationTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory(prefix="hug site ")
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        scripts = Path(sysconfig.get_path("scripts"))
        default = scripts / ("hug.exe" if os.name == "nt" else "hug")
        self.binary = Path(os.environ.get("HUG_BIN", default)).resolve()
        self.write("file.py", SOURCE)

    def write(self, path, content):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")

    def cli(self, *args, status=0):
        result = subprocess.run(
            [self.binary, "docs", ".", *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=str(self.root / "missing"), PATH=""),
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertFalse((self.root / "imported").exists())
        return result

    def build(self, destination="site"):
        self.cli("--build", destination)
        site = self.root / destination
        return {
            p.relative_to(site).as_posix(): p.read_bytes()
            for p in site.rglob("*")
            if p.is_file()
        }

    def test_reproducible_nested_site_with_namesakes_and_local_search(self):
        self.write(
            "README.md", "# Courier\n\n[Read the guide](docs/2.-shipping.md#weight)\n"
        )
        self.write("docs/10.-refunds.md", "Refunds\n")
        self.write(
            "docs/2.-shipping.md",
            "# Weight\n\n[Calculate](../reference/file/calculate_shipping/)\n\n![Box](box.png)",
        )
        self.write("docs/3.-examples/1.-local.md", "Local tips")
        self.write("docs/box.png", "local asset")
        self.write("docs/unrelated.png", "uncopied")
        self.write("other.py", SOURCE)
        self.write("hidden.py", "__all__=[]\ndef omitted(): pass")
        site = self.build()
        self.assertEqual(site, self.build("again"))
        home = site["index.html"].decode()
        self.assertLess(home.index(">Shipping<"), home.index(">Refunds<"))
        self.assertIn("<span>Examples</span>", home)
        self.assertIn("docs/2.-shipping/index.html#weight", home)
        guide = site["docs/2.-shipping/index.html"].decode()
        self.assertIn(
            'href="../../reference/file/calculate_shipping/index.html"', guide
        )
        self.assertIn('src="../../_hug/assets/docs/box.png"', guide)
        self.assertEqual(site["_hug/assets/docs/box.png"], b"local asset")
        entries = json.loads(site["_hug/index.json"])
        self.assertEqual(
            len([e for e in entries if e["title"] == "calculate_shipping"]), 2
        )
        self.assertTrue(any("Local tips" in e["text"] for e in entries))
        for module in ("file", "other"):
            reference = next(
                e for e in entries if e["group"] == f"Reference / {module}"
            )
            self.assertIn(f"{module}.calculate_shipping", reference["text"])
            self.assertIn(f"{module}.py:calculate_shipping", reference["text"])
        self.assertIn(b"--international", site["_hug/index.js"])
        self.assertIn("_hug/search.js", site)
        self.assertIn("_hug/theme.css", site)
        for hidden in [
            "secret-marker",
            "hidden-body",
            "_private",
            "_key",
            "omitted",
            "uncopied",
            str(self.root),
        ]:
            self.assertNotIn(hidden.encode(), b"".join(site.values()))

    def test_file_only_reference_renders_markdown_and_updates_search(self):
        site = self.build()
        path = "reference/file/calculate_shipping/index.html"
        self.assertIn(path.encode(), site["index.html"])
        for item in [
            "<strong>shipping</strong>",
            "kilograms",
            "calculate_shipping(10)",
            "--international / --no-international",
            "Required",
            "False",
            "hug run file.py:calculate_shipping --help",
        ]:
            self.assertIn(item.encode(), site[path])
        self.write("file.py", SOURCE.replace("international", "overseas"))
        updated = self.build("updated")
        for key in (path, "_hug/index.json"):
            self.assertNotIn(b"international", updated[key])
            self.assertIn(b"--overseas", updated[key])
            self.assertIn(b"--no-overseas", updated[key])

    def test_config_selects_one_module_excludes_other_files_and_escapes_html(self):
        self.write(
            "pyproject.toml",
            '[tool.hug.docs]\ntitle="Courier & Box"\nguides="manual"\nmodules=["file"]',
        )
        self.write("manual/help.md", "# Guide\n\n<script>unsafe()</script>")
        self.write("unrelated.py", "def incomplete(")
        self.write("docs/ignored.md", "unrelated")
        explanation = self.cli("--explain").stdout
        for selected in ["Courier & Box", "manual", "file", "pyproject.toml"]:
            self.assertIn(selected, explanation)
        site = self.build()
        guide = site["manual/help/index.html"].decode()
        self.assertIn("Courier &amp; Box", guide)
        self.assertNotIn("<script>unsafe()", guide)
        self.assertIn("&lt;script&gt;", guide)
        self.assertNotIn("docs/ignored/index.html", site)

    def test_invalid_links_fail_before_export_with_source_line(self):
        for link in [
            "[bad](missing.md)",
            "[bad](#absent)",
            "[outside](../../private.png)",
            "[bad](javascript:alert)",
            "[bad](JaVaScRiPt&colon;alert)",
            "![bad](https://example.com/image.png)",
            "[source](../file.py)",
        ]:
            with self.subTest(link=link):
                body = "# Guide\n\n" + link
                self.write("docs/guide.md", body)
                error = self.cli("--build", "site", status=2).stderr
                self.assertIn("docs/guide.md:3", error)
                self.assertFalse((self.root / "site").exists())
                self.assertEqual(
                    (self.root / "docs/guide.md").read_text(encoding="utf-8"), body
                )

    def test_existing_destinations_and_collisions_are_never_overwritten(self):
        (self.root / "site").mkdir()
        self.cli("--build", "site", status=2)
        self.assertEqual(list((self.root / "site").iterdir()), [])
        self.write("site/user.txt", "keep")
        self.cli("--build", "site", status=2)
        self.assertEqual((self.root / "site/user.txt").read_bytes(), b"keep")
        self.write("file/__init__.py", SOURCE)
        self.assertIn("colliding", self.cli("--build", "new", status=2).stderr)
        self.assertFalse((self.root / "new").exists())

    @unittest.skipIf(os.name == "nt", "symlinks require extra Windows permissions")
    def test_never_follow_asset_or_guide_symlinks(self):
        self.write("outside/secret.md", "secret-marker")
        (self.root / "docs").symlink_to(self.root / "outside")
        self.assertNotIn(b"secret-marker", b"".join(self.build().values()))
        (self.root / "file.png").symlink_to(self.root / "file.py")
        self.write("README.md", "![image](file.png)")
        self.cli("--build", "new", status=2)
        self.assertFalse((self.root / "new").exists())


if __name__ == "__main__":
    unittest.main()

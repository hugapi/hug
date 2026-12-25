"""Check the installed CLI with no usable project interpreter."""

import json
import os
import subprocess
import sysconfig
import tempfile
import unittest
from pathlib import Path

SHIPPING = '''from pathlib import Path
Path("imported").touch()
import imaginary_dependency


def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)
'''


class StaticCliTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory(prefix="hug static ")
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        scripts = Path(sysconfig.get_path("scripts"))
        default = scripts / ("hug.exe" if os.name == "nt" else "hug")
        self.binary = Path(os.environ.get("HUG_BIN", default)).resolve()
        self.file = self.root / "file.py"
        self.file.write_text(SHIPPING, encoding="utf-8")

    def cli(self, *args, status=0):
        empty = str(self.root)
        env = dict(
            os.environ,
            PATH=empty,
            PYTHONHOME=empty,
            VIRTUAL_ENV=empty,
            HUG_PYTHON=str(self.root / "missing-python"),
        )
        result = subprocess.run(
            [self.binary, *args],
            cwd=self.root,
            check=False,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result)
        self.assertFalse((self.root / "imported").exists())
        if status:
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr)
        return result

    def test_inspect_shows_the_python_signature_and_controls(self):
        output = self.cli("inspect", "calculate_shipping").stdout
        self.assertIn("file.py:calculate_shipping", output)
        self.assertIn("(line 6)", output)
        self.assertIn("weight: float", output)
        self.assertIn("international: bool = False", output)
        self.assertIn("checkbox", output)
        self.assertIn("number", output)

    def test_json_uses_relative_identity_and_tracks_a_source_edit(self):
        def inspect():
            output = self.cli("inspect", "file.calculate_shipping", "--json")
            self.assertEqual(output.stderr, "")
            report = json.loads(output.stdout)
            self.assertEqual(report["version"], 1)
            self.assertEqual(report["target"], "file.py:calculate_shipping")
            return report["fields"]

        weight, international = inspect()
        self.assertEqual(weight["name"], "weight")
        self.assertTrue(weight["required"])
        self.assertEqual(weight["type"], "float")
        self.assertEqual(international["control"], "checkbox")
        self.assertFalse(international["required"])
        self.file.write_text(SHIPPING.replace("float", "int"), encoding="utf-8")
        self.assertEqual(inspect()[0]["type"], "int")

    def test_markdown_for_an_explicit_function_ignores_broken_neighbours(self):
        (self.root / "unfinished.py").write_text("def incomplete(", encoding="utf-8")
        error = self.cli("docs", "calculate_shipping", status=2).stderr
        self.assertIn("unfinished.py", error)
        self.assertIn("file.py:name", error)
        docs = self.cli("docs", "file.py:calculate_shipping").stdout
        self.assertTrue(docs.startswith("# calculate_shipping"))
        self.assertIn("Calculate the cost of shipping a package.", docs)
        self.assertNotIn("imaginary_dependency", docs)

    def test_namesakes_never_choose_an_arbitrary_module(self):
        (self.root / "other.py").write_text(SHIPPING, encoding="utf-8")
        for action in ("inspect", "docs", "run", "ui"):
            with self.subTest(action=action):
                error = self.cli(action, "calculate_shipping", status=2).stderr
                self.assertLess(
                    error.index("file.py:calculate_shipping"),
                    error.index("other.py:calculate_shipping"),
                )
        self.cli("inspect", "other.py:calculate_shipping")

    def test_module_exports_and_private_helpers(self):
        self.file.write_text(
            SHIPPING + "\n__all__ = []\ndef _helper(): pass\n", encoding="utf-8"
        )
        for target in ("calculate_shipping", "_helper"):
            for action in ("docs", "inspect", "ui"):
                with self.subTest(action=action, target=target):
                    self.cli(action, target, status=2)
            self.cli("docs", f"file.py:{target}", status=2)
            self.cli("ui", "--no-open", f"file.py:{target}", status=2)
            self.cli("inspect", f"file.py:{target}")
        self.assertIn(
            "No public functions", self.cli("ui", "--no-open", ".", status=2).stderr
        )

    def test_dynamic_exports_and_duplicate_definitions_are_errors(self):
        self.file.write_text(SHIPPING + "\n__all__ = compute()\n", encoding="utf-8")
        error = self.cli("inspect", "calculate_shipping", status=2).stderr
        self.assertIn("__all__", error)
        self.file.write_text(SHIPPING + SHIPPING, encoding="utf-8")
        error = self.cli("ui", "--no-open", "file.py", status=2).stderr
        self.assertIn("distinct names", error)

    def test_raw_defaults_and_private_fields_are_never_rendered(self):
        self.file.write_text(
            'def report(value=get("sentinel"), token=987654, _hidden=4): pass',
            encoding="utf-8",
        )
        for args in (
            ("inspect", "report"),
            ("inspect", "report", "--json"),
            ("docs", "report"),
        ):
            output = self.cli(*args).stdout
            for private in ("_hidden", "sentinel", "987654"):
                self.assertNotIn(private, output)


if __name__ == "__main__":
    unittest.main()

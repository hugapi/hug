"""Local run diagnostics for imports made by the selected Python function."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_runtime import HUG


class ApplicationImportTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def invoke(self, source, status=1):
        (self.root / "app.py").write_text(source)
        result = subprocess.run(
            [HUG, "run", "app.py:make"],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, status, result)
        return result

    def test_local_import_names_root_and_location_without_replaying(self):
        result = self.invoke("""def make():
    with open("calls", "a") as log:
        log.write("called")
    from missing_art_tools.image import new as _call
    return _call()
""")
        self.assertEqual((self.root / "calls").read_text(), "called")
        self.assertEqual(result.stdout, "")
        for hint in (
            "HUG-IMPORT-001",
            "make at line 4",
            "'missing_art_tools'",
            "--include",
            "--wheel",
            "Distribution and import names can differ",
            "partial changes",
        ):
            self.assertIn(hint, result.stderr)
        for hidden in ("Traceback", "pip install", str(self.root)):
            self.assertNotIn(hidden, result.stderr)

    def test_included_sibling_runs(self):
        (self.root / "palette.py").write_text("blue = 255")
        result = self.invoke(
            "def make():\n    import palette\n    return palette.blue", 0
        )
        self.assertEqual(result.stdout.strip(), "255")
        self.assertEqual(result.stderr, "")

    def test_missing_import_during_error_handling_keeps_original_failure(self):
        result = self.invoke("""def make():
    try:
        return 1 / 0
    except ArithmeticError:
        import missing_reporter
""")
        self.assertIn("ZeroDivisionError", result.stderr)
        self.assertIn("ModuleNotFoundError", result.stderr)
        self.assertNotIn("HUG-IMPORT-001", result.stderr)

    def test_coding_and_nested_errors_keep_their_tracebacks(self):
        (self.root / "palette.py").write_text("import missing_inside_palette")
        for statement, detail in (
            ("import palette", "missing_inside_palette"),
            ("from json import missing_color", "cannot import name"),
            ("import json.missing_color", "json.missing_color"),
            ("__import__('missing_dynamic')", "missing_dynamic"),
            ("raise ModuleNotFoundError('custom', name='palette')", "custom"),
            ("return typo", "NameError"),
        ):
            with self.subTest(statement=statement):
                result = self.invoke(f"def make():\n    {statement}\n")
                self.assertIn("Traceback", result.stderr)
                self.assertIn(detail, result.stderr)
                self.assertNotIn("HUG-IMPORT-001", result.stderr)

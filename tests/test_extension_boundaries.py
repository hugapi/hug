"""Exercise the same offline source check used by CI."""

import runpy
import tempfile
import unittest
from pathlib import Path


class Boundary(unittest.TestCase):
    def test_nested_package(self):
        check = runpy.run_path(
            str(
                Path(__file__).resolve().parents[1]
                / "tools/check_extension_boundaries.py"
            )
        )["check"]
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "flutter").mkdir()
        (root / "flutter/runtime.py").touch()
        module = root / "extensions/demo/src/demo/nested/widget.py"
        module.parent.mkdir(parents=True)
        module.write_text("from . import _local\nfrom hug.extensions import Widget\n")
        check(root)
        for snippet in (
            "from hug import _native",
            "from hug import extensions as e\ne._settings()",
            "from hug import extensions\nextensions._settings()",
            "import hug._native as native",
            "from hug._worker import run",
            "import hug as h\nh.extensions._settings()",
            'importlib.import_module("hug._worker")',
        ):
            with self.subTest(snippet=snippet):
                module.write_text(snippet)
                with self.assertRaisesRegex(SystemExit, "widget.py:"):
                    check(root)

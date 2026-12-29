"""Exercise the same offline source check used by CI."""

import io
import runpy
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools/check_extension_boundaries.py"


class Boundary(unittest.TestCase):
    def test_nested_package(self):
        check = runpy.run_path(str(TOOL))["check"]
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "flutter").mkdir()
        (root / "flutter/runtime.py").touch()
        module = root / "extensions/demo/src/demo/nested/widget.py"
        module.parent.mkdir(parents=True)
        module.write_text(
            "from . import _local\nfrom hug.extensions import Widget\n"
            "api = hug.extensions\napi = make_obj()\napi._private()\n"
            "name = Widget.__name__\n"
            "def other(Widget): return Widget._helper()\n"
        )
        check(root)
        for snippet in (
            "from hug import _native",
            "import hug\n@hug._native\ndef f(hug): pass",
            "import hug\ndef f(hug=hug._native): pass",
            "from hug import extensions\ndef f(extensions: extensions._settings): pass",
            "def f(hug):\n import hug\n return hug._native",
            "def f(hug):\n import hug.extensions\n return hug.extensions._settings()",
            "(api := hug.extensions)._settings()",
            "def f():\n if True:\n  import hug as h\n api = h.extensions\n api._settings()",
            'import hug, builtins\nbuiltins.getattr(hug, "_native")',
            'from builtins import getattr\ngetattr(hug, "_native")',
            'import builtins\nbuiltins.__import__("hug._native")',
            "api: object = hug.extensions\napi._settings()",
            "if (api := hug.extensions): api._settings()",
            "from hug import extensions as e\ne._settings()",
            "from hug import extensions\nextensions._settings()",
            "import hug._native as native",
            "from hug._worker import run",
            "import hug as h\nh.extensions._settings()",
            'importlib.import_module("hug._worker")',
            'from importlib import import_module as load\nload("hug._native")',
            'import importlib as lib\nlib.import_module("._worker", package="hug")',
            'import hug as h\ngetattr(h, "_native")',
            "from hug.extensions import Widget as W\nW._settings()",
            "import hug as h\napi = h.extensions\napi._settings()",
        ):
            with self.subTest(snippet=snippet):
                module.write_text(snippet)
                with self.assertRaisesRegex(SystemExit, "widget.py:"):
                    check(root)

    def test_alternate_studio_host(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "flutter").mkdir()
        (root / "flutter/runtime.py").touch()
        host = root / "designer/flutter/launch.py"
        host.parent.mkdir(parents=True)
        host.write_text("from hug import _native")
        with self.assertRaisesRegex(SystemExit, "launch.py:1"):
            runpy.run_path(str(TOOL))["check"](root)

    def test_distribution_files_without_import_or_extraction(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        wheel = root / "demo-1-py3-none-any.whl"
        source = root / "demo-1.tar.gz"

        def run(*patterns):
            return subprocess.run(
                [sys.executable, "-I", TOOL, *patterns],
                check=False,
                cwd=root,
                text=True,
                capture_output=True,
                timeout=15,
            )

        def build(snippet):
            data = snippet.encode()
            with zipfile.ZipFile(wheel, "w") as archive:
                archive.writestr("demo/generated.pyi", data)
                archive.writestr("demo/__init__.py", 'open("imported", "w").close()')
            with tarfile.open(source, "w:gz") as archive:
                member = tarfile.TarInfo("demo-1/src/demo/generated.py")
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))

        build("from hug.extensions import Widget")
        result = run("*.whl", "*.tar.gz")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("3 Python files", result.stdout)
        self.assertFalse((root / "imported").exists())
        self.assertFalse((root / "demo-1").exists())
        build("from hug import _native")
        result = run("*.whl", "*.tar.gz")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f"{wheel.name}:demo/generated.pyi:1", result.stderr)
        self.assertIn(f"{source.name}:demo-1/src/demo/generated.py:1", result.stderr)
        self.assertNotEqual(run("*.whl", "missing*.tar.gz").returncode, 0)
        with zipfile.ZipFile(wheel, "w") as archive:
            archive.writestr("demo/README", "")
        self.assertNotEqual(run(wheel.name).returncode, 0)

"""Verify an installed core wheel's optional dependencies without third-party tools."""

import importlib.metadata
import importlib.util
import os
import re
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
BASE_ONLY = __name__ == "__main__" and "--base-only" in sys.argv


class NativeDistribution(unittest.TestCase):
    @unittest.skipUnless(os.getenv("HUG_TRIAL_WHEEL"), "requires a trusted local wheel")
    def test_same_version_with_different_bytes_fails_verification(self):
        source = Path(os.environ["HUG_TRIAL_WHEEL"]).resolve()
        checker = Path(__file__).resolve().parents[1] / "tools/check_wheel.py"
        changed = self.root / source.name
        with ZipFile(source) as wheel, ZipFile(changed, "w") as other:
            for item in wheel.infolist():
                data = wheel.read(item)
                if item.filename == "_hug_dev/__init__.py":
                    data += b"\n"
                other.writestr(item.filename, data)
        result = subprocess.run(
            [sys.executable, "-IB", checker, "--installed", changed],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("_hug_dev/__init__.py differs from the wheel", result.stderr)

    def test_every_python_dependency_requires_its_own_extra(self):
        for retired in (
            "_desktop",
            "_adaptive_desktop",
            "_project_desktop",
            "_library_desktop",
        ):
            self.assertIsNone(importlib.util.find_spec(f"hug.{retired}"))
        metadata = importlib.metadata.metadata("hug")
        self.assertEqual(metadata["Requires-Python"], ">=3.11")
        dev = "hug-dev==3.0.0a3"
        full = [dev, "hug-http==3.0.0a3", "hug-mcp==3.0.0a3"]
        expected = {
            "cli": ["hug-cli==3.0.0a3"],
            "http": ["hug-http==3.0.0a3"],
            "storage": ["hug-storage==3.0.0a3"],
            "tui": ["hug-tui==3.0.0a3"],
            "dev": [dev, "hug-http==3.0.0a3", "hug-mcp==3.0.0a3"],
            "graphql": [*full, "hug-graphql==0.1.0a2"],
            "tasks": [*full, "hug-tasks==0.1.0a2"],
            "app": [*full, "hug-flutter==0.1.0a2"],
            "ui": [*full, "hug-flutter==0.1.0a2"],
            "aws": [*full, "boto3[crt]<2,>=1.41"],
            "mcp": ["hug-mcp==3.0.0a3"],
            "mcp-sdk": [
                *full,
                "mcp<2,>=1.30",
                "packaging>=24.2",
                "docstring-parser<1,>=0.17",
            ],
            "studio": [*full, "hug-studio==0.1.0a2"],
            "scripts": [*full, "packaging>=24.2"],
            "templates": [*full, "jinja2>=3.1.6"],
            "sites": [
                *full,
                "jinja2>=3.1.6",
                "markdown>=3.6",
                "pygments>=2.17",
                "beautifulsoup4>=4.12",
                "pillow>=11",
                "pyyaml>=6",
            ],
            "browser": [*full, "playwright>=1.49"],
        }
        # Naming a new extra without adding it to these two fails here.
        expected["everything"] = expected["all"] = {
            dependency for group in expected.values() for dependency in group
        }
        self.assertCountEqual(metadata.get_all("Provides-Extra", []), expected)
        # Allow either marker quote style. Never drop an unmarked requirement.
        actual = [
            re.sub(r"\s+", "", value).replace("'", '"')
            for value in metadata.get_all("Requires-Dist", [])
        ]
        self.assertCountEqual(
            actual,
            [
                f'{dep};extra=="{extra}"'
                for extra, group in expected.items()
                for dep in group
            ],
        )
        full = importlib.metadata.metadata("hug-dev")
        self.assertEqual(full["Requires-Python"], ">=3.11")
        self.assertCountEqual(
            full.get_all("Requires-Dist"),
            [f"{n}==3.0.0a3" for n in ("hug", "hug-cli", "hug-storage", "hug-tui")],
        )

    def setUp(self):
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="hug base "))
        )
        (self.root / "file.py").write_text(
            """from pathlib import Path
import sys
Path("imported").touch()

def quote(weight: float):
    import hug
    if {"PySide6", "shiboken6", "hug_studio", "boto3", "botocore", "awscrt", "graphql", "hug_graphql"}.intersection(sys.modules):
        raise RuntimeError("Unexpected user interface import")
    return weight * 1.25
""",
            encoding="utf-8",
        )

    def launch(self, *args, code):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, code, result)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def test_worker_defers_extension_discovery_and_preserves_public_exports(self):
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                """
import sys
import hug._worker
assert "hug.extensions" not in sys.modules
assert "hug._compat" not in sys.modules
assert "surface" in dir(hug)
assert hug.surface.bounds("int", ge=1, le=200)
from hug import progress, component, add_middleware
from hug import extensions, surface, _compat
assert progress is extensions.progress
assert component is surface.component
assert add_middleware is _compat.add_middleware
assert set(hug.__all__) <= set(dir(hug))
""",
            ],
            check=True,
            cwd=self.root,
        )

    def test_plain_command_never_loads_the_optional_interfaces(self):
        result = self.launch("run", "quote", "10", code=0)
        self.assertEqual(result.stdout, "12.5\n")
        self.assertTrue((self.root / "imported").is_file())

    def test_absent_backends_stop_before_project_import(self):
        for module, extra, args in (
            ("hug_flutter", "app", ("ui",)),
            ("hug_flutter", "app", ("web",)),
            ("hug_flutter", "app", ("ui", "--native")),
            ("hug_studio", "studio", ("design", "--web", "--no-open")),
            ("hug_studio", "studio", ("design", "--native")),
        ):
            with self.subTest(args=args):
                installed = importlib.util.find_spec(module)
                if installed is not None and not BASE_ONLY:
                    self.skipTest(f"{module} is installed")
                self.assertIsNone(installed)
                result = self.launch(*args, "quote", code=2)
                self.assertIn(f"hug[{extra}]", result.stderr)
                if args == ("ui",):
                    self.assertIn("hug web --html", result.stderr)
                self.assertFalse(result.stdout)
                self.assertFalse((self.root / "imported").exists())


if __name__ == "__main__":
    if BASE_ONLY:
        sys.argv.remove("--base-only")
    unittest.main()

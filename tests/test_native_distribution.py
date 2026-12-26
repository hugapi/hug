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
    def test_installed_payload_matches_trial_wheel(self):
        # pip can add Qt without replacing a different same-version build.
        # Follow the installed RECORD for the relocated script, but compare
        # actual bytes rather than relying on the installed hashes.
        distribution = importlib.metadata.distribution("hug")
        installed = {
            entry.as_posix(): entry.locate() for entry in distribution.files or ()
        }
        info = f"hug-{distribution.version}"
        script = f"{info}.data/scripts/{HUG.name}"
        launchers = [path for path in installed.values() if path.name == HUG.name]
        self.assertEqual(len(launchers), 1)
        self.assertTrue(HUG.samefile(launchers[0]))
        installed[script] = launchers[0]
        with ZipFile(os.environ["HUG_TRIAL_WHEEL"]) as wheel:
            members = {
                entry.filename for entry in wheel.infolist() if not entry.is_dir()
            }
            self.assertIn(script, members)
            self.assertIn("hug/__init__.py", members)
            self.assertEqual(
                {name for name in members if name.startswith("hug/")},
                {
                    name
                    for name in installed
                    if name.startswith("hug/") and "/__pycache__/" not in name
                },
            )
            # Installers rewrite RECORD and add their own metadata.
            for name in sorted(members - {f"{info}.dist-info/RECORD"}):
                self.assertIn(name, installed)
                self.assertTrue(
                    installed[name].read_bytes() == wheel.read(name),
                    f"{name} differs from HUG_TRIAL_WHEEL. Install the exact wheel in a fresh environment.",
                )

    def test_every_python_dependency_requires_its_own_extra(self):
        metadata = importlib.metadata.metadata("hug")
        self.assertEqual(metadata["Requires-Python"], ">=3.11")
        expected = {
            "native": "PySide6-Essentials<7,>=6.8",
            "studio": "hug-studio==0.1.0a1",
            "scripts": "packaging>=24.2",
            "templates": "Jinja2>=3.1.6",
            "browser": "playwright>=1.49",
        }
        self.assertCountEqual(metadata.get_all("Provides-Extra", []), expected.keys())
        # Allow either marker quote style. Never drop an unmarked requirement.
        actual = [
            re.sub(r"\s+", "", value).replace("'", '"')
            for value in metadata.get_all("Requires-Dist", [])
        ]
        self.assertCountEqual(
            actual, [f'{dep};extra=="{extra}"' for extra, dep in expected.items()]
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
    if {"PySide6", "shiboken6", "hug_studio"}.intersection(sys.modules):
        raise RuntimeError("Unexpected user interface import")
    return weight * 1.25
""",
            encoding="utf-8",
        )

    def launch(self, *args, code):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, QT_QPA_PLATFORM="offscreen"
            ),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, code, result)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def test_plain_command_never_loads_the_optional_interfaces(self):
        result = self.launch("run", "quote", "10", code=0)
        self.assertEqual(result.stdout, "12.5\n")
        self.assertTrue((self.root / "imported").is_file())

    def test_absent_backends_stop_before_project_import(self):
        for module, extra, args in (
            ("PySide6", "native", ("ui",)),
            ("PySide6", "native", ("ui", "--native")),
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
                    self.assertIn("--web", result.stderr)
                self.assertFalse(result.stdout)
                self.assertFalse((self.root / "imported").exists())


if __name__ == "__main__":
    if BASE_ONLY:
        sys.argv.remove("--base-only")
    unittest.main()

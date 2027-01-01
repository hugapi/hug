"""A sibling designer can coexist with Hug without becoming part of its release."""

import importlib.metadata
import re
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

from test_runtime import HUG

ROOT = Path(__file__).resolve().parents[1]


class DesignerIsolation(unittest.TestCase):
    def test_hug_owns_neither_designer_package_nor_executable(self):
        # Inspect ownership so this still works when both wheels are installed.
        for name in ("hug", "hug-cli", "hug-storage", "hug-tui", "hug-dev"):
            files = importlib.metadata.distribution(name).files
            self.assertTrue(files)
            for file in files:
                self.assertNotRegex(
                    file.as_posix(), r"(?i)(^|/)(hug[-_]studio|studio)([./]|$)"
                )
        hug = importlib.metadata.distribution("hug")
        self.assertIn("studio", hug.metadata.get_all("Provides-Extra"))
        studio = []
        for requirement in hug.requires or ():
            if re.match(r"(?i)^hug[-_.]+studio\b", requirement):
                studio.append(requirement)
        self.assertCountEqual(
            [re.sub(r"\s+", "", item).replace("'", '"') for item in studio],
            [
                f'hug-studio==0.1.0a2;extra=="{extra}"'
                for extra in ("studio", "all", "everything")
            ],
        )
        with (ROOT / "Cargo.lock").open("rb") as lock:
            names = {item["name"] for item in tomllib.load(lock)["package"]}
        self.assertNotIn("hug-studio", names)

    def test_sibling_does_not_change_exported_handbook(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        project = root / "project"
        project.mkdir()
        shutil.copy(ROOT / "pyproject.toml", project)
        with (project / "pyproject.toml").open("rb") as config:
            modules = tomllib.load(config)["tool"]["hug"]["docs"]["modules"]
        for module in modules:
            path = project.joinpath(*module.split(".")).with_suffix(".py")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("def example(): pass\n", encoding="utf-8")

        def export(destination):
            subprocess.run(
                [HUG, "docs", ".", "--build", destination],
                cwd=project,
                check=True,
                capture_output=True,
                timeout=15,
            )
            return {
                file.relative_to(destination): file.read_bytes()
                for file in destination.rglob("*")
                if file.is_file()
            }

        before = export(root / "before")
        self.assertIn(Path("index.html"), before)
        designer = project / "designer"
        (designer / "docs").mkdir(parents=True)
        (designer / "docs/manual.md").write_text("# Designer only", encoding="utf-8")
        launcher = designer / "python/hug_studio/__main__.py"
        launcher.parent.mkdir(parents=True)
        launcher.write_text("def designer_only(): pass\n", encoding="utf-8")
        self.assertEqual(export(root / "after"), before)

"""A project alias launch must verify the same scoped catalog as the browser."""

import importlib.util
import json
import unittest

import test_web_command
from flutter_client import HAS_FLUTTER

SOURCE = """
from pathlib import Path
Path(__file__).with_name("imported").touch()
from build.helper import old

def calculate(distance: int):
    Path("called").touch()
    return 2 * distance

delivery = calculate
__all__ = ["delivery", "calculate", "old"]
"""
WATCH = """
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLineEdit

def _check():
    app = QApplication.instance()
    for window in app.topLevelWidgets():
        if window.isVisible() and window.findChild(QLineEdit, "distance") is not None:
            Path("title").write_text(window.windowTitle(), encoding="utf-8")
            app.quit()
            return
    QTimer.singleShot(20, _check)

QTimer.singleShot(20, _check)
QTimer.singleShot(5000, QApplication.instance().quit)
"""


class ProjectAlias(unittest.TestCase):
    command = test_web_command.WebCommand.command

    def setUp(self):
        test_web_command.WebCommand.setUp(self)
        build = self.root / "build"
        build.mkdir()
        (build / "__init__.py").touch()
        (build / "helper.py").write_text("def old(distance: int): return distance\n")
        self.source = self.root / "rates.py"
        self.source.write_text(SOURCE)

    def catalog(self, *flags):
        report = self.command(
            "library", "rates", "--root", ".", "--json", *flags, expected=0
        )
        self.assertFalse((self.root / "imported").exists())
        return {c["name"]: c for c in json.loads(report)["callables"]}

    def launch(self, name, review, *, expected=2):
        return self.command(
            "ui",
            f"rates.{name}",
            "--library-root",
            str(self.source.parent),
            "--trust-library",
            "--project-alias-review",
            review,
            expected=expected,
        )

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
    def test_excluded_reexport_does_not_make_local_alias_stale(self):
        self.source.write_text(SOURCE + WATCH)
        project = self.catalog("--project")
        self.assertNotIn("old", project)
        self.assertIn("old", self.catalog())
        self.assertIs(project["delivery"]["alias_form"], True)
        self.launch("delivery", project["delivery"]["review"], expected=0)
        self.assertTrue((self.root / "imported").exists())
        self.assertEqual((self.root / "title").read_text(encoding="utf-8"), "Delivery")
        self.assertFalse((self.root / "called").exists())

    def test_synthetic_or_wrong_selection_refused_before_import(self):
        project = self.catalog("--project")
        ordinary = self.catalog()
        for name, review in (
            ("delivery", "0000000000000000"),
            ("delivery", ordinary["delivery"]["review"]),
            ("delivery", project["calculate"]["review"]),
            ("calculate", project["calculate"]["review"]),
            ("old", ordinary["old"]["review"]),
        ):
            with self.subTest(name=name, review=review):
                # Project-only checks run inside the selected renderer. Rust
                # can reject some invalid selections even earlier.
                error = self.launch(name, review).lower()
                if not HAS_FLUTTER and "flutter client missing" in error:
                    self.assertIn(
                        "pip install --no-index --find-links=wheelhouse", error
                    )
                    self.assertIn('"hug[app]==3.0.0a2"', error)
                else:
                    self.assertIn("review", error)
                self.assertFalse((self.root / "imported").exists())

    def test_other_working_directory_refused_even_with_valid_review(self):
        review = self.catalog("--project")["delivery"]["review"]
        self.root = self.source.parent / "elsewhere"
        self.root.mkdir()
        self.assertIn("review", self.launch("delivery", review).lower())
        self.assertFalse(self.source.with_name("imported").exists())

    def test_changed_body_refused_before_import(self):
        review = self.catalog("--project")["delivery"]["review"]
        self.source.write_text(SOURCE.replace("2 * distance", "3 * distance"))
        error = self.launch("delivery", review)
        self.assertIn("review", error.lower())
        self.assertFalse((self.root / "imported").exists())

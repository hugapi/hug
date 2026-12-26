"""Browse source without imports and open only explicitly selected files."""

import importlib.util
import os
import subprocess
import sys
import sysconfig
import tempfile
import time
import unittest
import venv
from pathlib import Path
from unittest.mock import patch

from test_runtime import HUG, server_process

SOURCE = '''
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLineEdit

marker = Path(__file__).with_suffix(".imported")
marker.touch()

def estimate(weight: float):
    """Calculate postage."""
    marker.with_suffix(".called").touch()
    return weight * 1.25

quote = estimate

def _watch():
    app = QApplication.instance()
    (window,) = [w for w in app.topLevelWidgets() if w.isVisible()]
    draft = window.findChild(QLineEdit, "weight")
    if not marker.with_suffix(".ready").exists():
        draft.setText("12")
        marker.with_suffix(".title").write_text(window.windowTitle(), encoding="utf-8")
        marker.with_suffix(".ready").touch()
    if marker.with_suffix(".close").exists():
        marker.with_suffix(".draft").write_text(draft.text())
        app.quit()
        return
    QTimer.singleShot(25, _watch)

QTimer.singleShot(10, _watch)
QTimer.singleShot(12000, QApplication.instance().quit)
'''


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class ProjectDesktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        from hug._desktop_window import Window
        from hug._project_desktop import Project

        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QApplication.instance() or QApplication([])
        cls.test, cls.key = QTest, Qt.Key
        cls.window_cls, cls.project_cls = Window, Project

    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ, QT_QPA_PLATFORM="offscreen", HUG_PYTHON=sys.executable
            )
        )
        self.root = Path(
            self.enterContext(tempfile.TemporaryDirectory(prefix="my tools "))
        ).resolve()
        package = self.root / "parcel"
        package.mkdir()
        (package / "__init__.py").write_text(
            "from .local import estimate as ship\n", encoding="utf-8"
        )
        self.local = package / "local.py"
        self.other = self.root / "other.py"
        for path in (self.local, self.other, package / "_hidden.py"):
            path.write_text(SOURCE, encoding="utf-8")
        (self.root / "broken.py").write_text("def unfinished(", encoding="utf-8")
        self.window = self.window_cls()
        self.project = self.project_cls(HUG, self.root)
        self.window.setWidgetResizable(True)
        self.window.setWidget(self.project)
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)
        self.addCleanup(self.project.end_session)
        self.addCleanup(self.release)
        self.window.show()
        self.wait(lambda: self.project.isEnabled())

    def release(self):
        for module in (self.local, self.other):
            module.with_suffix(".close").touch()

    def wait(self, ready):
        deadline = time.monotonic() + 10
        while not ready() and time.monotonic() < deadline:
            self.test.qWait(10)
        self.assertTrue(ready(), self.project.status.text())

    def browse(self, term):
        search = self.project.search
        search.setFocus()
        search.setText(term)
        self.test.keyClick(search, self.key.Key_Return)
        self.wait(lambda: self.project.isEnabled())

    def confirm(self):
        self.assertFalse(self.project.open_button.isEnabled())
        self.project.trust.setFocus()
        self.test.keyClick(self.project.trust, self.key.Key_Space)
        self.assertTrue(self.project.open_button.isEnabled())
        self.test.keyClick(self.project.open_button, self.key.Key_Space)
        self.wait(lambda: self.project.isEnabled())

    def test_keyboard_search_reexports_and_collisions_stay_source_only(self):
        project = self.project
        self.browse("parcel")
        self.assertEqual(project.items.count(), 2)
        project.search.setText("ship")
        self.assertIn("reexport (parcel.local.estimate)", project.review.toPlainText())
        self.assertFalse(project.trust.isVisible())
        self.browse("parcel.local · source")
        self.assertEqual(project.module, "parcel.local")
        project.search.setText("postage")
        self.assertIn("parcel.local.estimate", project.review.toPlainText())
        project.search.setText("quote")
        self.assertIn("alias (parcel.local.estimate)", project.review.toPlainText())
        self.assertEqual(project.open_button.text(), "Open parcel/local.py")
        project.trust.setChecked(True)
        project.search.setText("not present")
        self.assertFalse(project.open_button.isEnabled())
        project.search.clear()
        self.assertFalse(project.trust.isChecked())
        for _ in range(2):
            project.up.click()
            self.wait(lambda: project.isEnabled())
        self.browse("other")
        self.assertIn("other.estimate", project.review.toPlainText())
        self.assertFalse(list(self.root.rglob("*.imported")))

    def test_filter_authored_interfaces_by_keyboard_without_invoking(self):
        self.other.write_text(
            """import hug
from pathlib import Path
marker = Path(__file__).with_suffix(".imported")
marker.touch()
def _identify(request): marker.touch()
@hug.cli("quote")
@hug.get("/quote")
def quote(weight: int): return weight
@hug.post("/reserve", provide={"_actor": _identify})
def reserve(weight: int, _actor): marker.touch()
@hug.stream("/events")
def events(): yield 1
@hug.ui("/edit")
def edit(): pass
@hug.page("/", provide={"_actor": _identify})
def home(_actor): return hug.text("Welcome")
""",
            encoding="utf-8",
        )
        project = self.project
        surface = project.surface
        self.assertFalse(surface.isVisible())
        self.browse("other")
        self.assertTrue(surface.isVisible())
        self.assertEqual(surface.currentText(), "All")
        self.assertEqual(project.items.count(), 6)
        surface.setFocus()
        for interface, name in zip(
            ("GET", "POST", "Stream", "Page", "UI", "CLI"),
            ("quote", "reserve", "events", "home", "edit", "quote"),
            strict=True,
        ):
            project.trust.setChecked(True)
            self.test.keyClick(surface, self.key.Key_Down)
            self.assertEqual(surface.currentText(), interface)
            rows = [project.items.item(i) for i in range(project.items.count())]
            self.assertEqual(
                [r for r in rows if not r.isHidden()], [project.items.currentItem()]
            )
            detail = project.review.toPlainText()
            self.assertIn(f"other.{name}", detail)
            self.assertNotIn("_actor", detail)
            self.assertNotIn("_identify", detail)
            self.assertIn("access checks", detail)
            self.assertFalse(project.trust.isChecked())
            self.assertTrue(project.open_button.isVisible())
            self.assertFalse(project.open_button.isEnabled())
        self.assertIn("GET, CLI", detail)
        project.search.setText("reserve")
        self.assertIsNone(project.items.currentItem())
        surface.setCurrentText("POST")
        self.assertIn("other.reserve", project.review.toPlainText())
        self.test.keyClick(surface, self.key.Key_Tab)
        self.assertTrue(project.items.hasFocus())
        self.test.keyClick(project.items, self.key.Key_Return)
        self.assertTrue(project.review.hasFocus())
        project.up.click()
        self.wait(project.isEnabled)
        self.assertFalse(surface.isVisible())
        self.browse("other")
        self.assertEqual(surface.currentText(), "All")
        self.assertFalse(project.apps)
        self.assertFalse(self.other.with_suffix(".imported").exists())

    def test_accessible_interface_selection_requires_commit_and_resets_trust(self):
        from PySide6.QtGui import QAccessible

        self.addCleanup(QAccessible.setActive, QAccessible.isActive())
        QAccessible.setActive(True)
        self.other.write_text(
            "import hug\n@hug.page('/')\ndef home(): return hug.text('Hello')\n"
            "@hug.get('/check')\ndef check(): pass\n",
            encoding="utf-8",
        )
        self.browse("other")
        project = self.project
        project.trust.setChecked(True)
        self.assertTrue(project.open_button.isEnabled())
        surface = project.surface
        surface.setFocus()
        combo = QAccessible.queryAccessibleInterface(surface)
        for key in (self.key.Key_Escape, self.key.Key_Return):
            actions = combo.actionInterface()
            actions.doAction(actions.showMenuAction())
            self.app.processEvents()
            menu = combo.child(0)
            get = menu.child(1)
            self.assertEqual(get.text(QAccessible.Text.Name), "GET")
            self.assertTrue(menu.selectionInterface().select(get))
            self.app.processEvents()
            self.assertEqual(surface.view().currentIndex().row(), 1)
            self.assertEqual(surface.currentText(), "All")
            self.assertTrue(project.trust.isChecked())
            self.test.keyClick(surface.view(), key)
            self.app.processEvents()
            self.assertFalse(surface.view().isVisible())
            committed = key == self.key.Key_Return
            self.assertEqual(
                combo.text(QAccessible.Text.Value), "GET" if committed else "All"
            )
            self.assertEqual(project.trust.isChecked(), not committed)
            self.assertEqual(project.open_button.isEnabled(), not committed)
        self.assertIn("other.check", project.review.toPlainText())
        self.assertFalse(project.apps)

    def test_registered_api_filter_does_not_enable_launch(self):
        self.other.write_text(
            "import hug\n@hug.get('/check')\ndef check(): pass\ndef helper(): pass\n",
            encoding="utf-8",
        )
        self.browse("other")
        project = self.project
        self.assertEqual(project.surface.count(), 2)
        project.surface.setCurrentText("GET")
        self.assertIn("other.check", project.review.toPlainText())
        self.assertFalse(project.trust.isVisible())
        self.assertFalse(project.open_button.isVisible())
        project.search.setText("helper")
        self.assertIsNone(project.items.currentItem())
        project.search_project.click()
        self.wait(project.isEnabled)
        self.assertFalse(project.surface.isVisible())
        self.assertIn("other.helper", project.review.toPlainText())

    def test_changed_signature_or_body_requires_new_confirmation(self):
        self.browse("other")
        self.other.write_text(SOURCE.replace("1.25", "4.50"), encoding="utf-8")
        self.confirm()
        self.assertIn("changed", self.project.status.text())
        self.assertFalse(self.project.trust.isChecked())
        self.assertFalse(self.project.apps)
        self.assertFalse(self.other.with_suffix(".imported").exists())

    def test_grouped_module_review_tracks_visible_order_and_settings_changes(self):
        self.other.write_text(
            """from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QListWidget

Path("other.imported").touch()

def quote(weight: int): return weight
def add(a: int, b: int): return a + b
def tax(amount: int): return amount
def discount(amount: int): return amount
def broken(x): return x

def _ready():
    app = QApplication.instance()
    window = next(w for w in app.topLevelWidgets() if w.isVisible())
    names = window.findChild(QListWidget)
    Path("titles").write_text(",".join(names.item(i).text() for i in range(names.count())))
    app.quit()

QTimer.singleShot(50, _ready)
""",
            encoding="utf-8",
        )
        layout = self.root / "hug.layout.toml"
        settings = """[modules."other.py"]
layout = "sidebar"
hidden = ["other.py:add"]
order = ["other.py:tax"]
groups = {"other.py:tax" = "Billing", "other.py:quote" = "Billing"}
"""
        layout.write_text(settings, encoding="utf-8")
        self.browse("other")
        project = self.project
        self.assertTrue(project.module_tools.isVisible())
        self.assertIn("Set by hug.layout.toml", project.module_tools.toPlainText())
        self.assertEqual(
            project.module_tools.toPlainText().splitlines()[1:],
            ["Billing · tax, quote", "Other tools · discount"],
        )
        self.assertIn("other.add", project.review.toPlainText())
        self.assertIn("Not shown", project.review.toPlainText())
        project.search.setText("quote")
        self.assertNotIn("Not shown", project.review.toPlainText())
        self.assertFalse(self.other.with_suffix(".imported").exists())
        layout.write_text(settings.replace("Billing", "Pricing"), encoding="utf-8")
        self.confirm()
        self.assertIn("changed", project.status.text())
        self.assertIn("Pricing · tax, quote", project.module_tools.toPlainText())
        self.assertFalse(project.trust.isChecked())
        self.assertFalse(self.other.with_suffix(".imported").exists())
        self.confirm()
        self.wait(lambda: not project.apps)
        self.assertEqual(
            (self.root / "titles").read_text(), "Pricing,Tax,Quote,Other tools,Discount"
        )
        project.up.click()
        self.wait(project.isEnabled)
        self.assertFalse(project.module_tools.isVisible())

    def test_changed_package_initializer_requires_review_before_import(self):
        self.browse("parcel")
        self.browse("parcel.local · source")
        self.assertIn("parcel/__init__.py", self.project.imports.text())
        initializer = self.local.parent / "__init__.py"
        initializer.write_text(
            "from pathlib import Path\nPath('parent.imported').touch()\n",
            encoding="utf-8",
        )
        self.confirm()
        self.assertIn("changed", self.project.status.text())
        self.assertFalse(self.project.trust.isChecked())
        self.assertFalse(list(self.root.rglob("*.imported")))

    def test_project_search_is_explicit_and_only_browses_the_selected_module(self):
        self.browse("other")
        project = self.project
        project.search.setText("postage")
        self.assertTrue(project.trust.isVisible())
        project.trust.setChecked(True)
        self.assertTrue(project.open_button.isEnabled())
        self.assertEqual(project.module, "other")
        self.assertFalse(project.searching)
        project.search_project.setFocus()
        self.test.keyClick(project.search_project, self.key.Key_Space)
        self.wait(project.isEnabled)
        self.assertTrue(project.searching)
        self.assertIsNone(project.catalog)
        self.assertFalse(project.trust.isVisible())
        self.assertFalse(project.trust.isChecked())
        self.assertFalse(project.open_button.isEnabled())
        self.assertIn("Skipped", project.status.text())  # broken.py
        modules = [project.items.item(i).module for i in range(project.items.count())]
        self.assertIn("other", modules)
        self.assertIn("parcel.local", modules)
        self.assertNotIn("parcel._hidden", modules)
        project.items.setCurrentRow(modules.index("parcel.local"))
        self.assertIn("parcel.local.estimate", project.review.toPlainText())
        self.test.keyClick(project.items, self.key.Key_Return)
        self.wait(project.isEnabled)
        self.assertEqual(project.module, "parcel.local")
        self.assertFalse(project.searching)
        self.assertTrue(project.trust.isVisible())
        self.assertFalse(project.trust.isChecked())
        self.assertFalse(project.open_button.isEnabled())
        self.assertFalse(project.apps)
        self.assertFalse(list(self.root.rglob("*.imported")))

    def test_return_and_keypad_enter_activate_one_visible_row_without_trust(self):
        from PySide6.QtCore import Qt

        project = self.project
        activated = []
        project.items.itemActivated.connect(lambda row: activated.append(row.text()))
        project.search.setText("other")
        project.items.setFocus()
        self.test.keyClick(
            project.items, self.key.Key_Enter, Qt.KeyboardModifier.KeypadModifier
        )
        self.wait(project.isEnabled)
        self.assertEqual(project.module, "other")
        self.assertEqual(len(activated), 1)
        project.items.setFocus()
        self.test.keyClick(project.items, self.key.Key_Return)
        self.assertTrue(project.review.hasFocus())
        self.assertEqual(len(activated), 2)
        self.assertFalse(project.trust.isChecked())
        self.assertFalse(project.open_button.isEnabled())
        project.search.setText("nothing matches")
        self.assertIsNone(project.items.currentItem())
        project.items.setFocus()
        self.test.keyClick(project.items, self.key.Key_Enter)
        self.assertEqual(len(activated), 2)
        self.assertFalse(project.apps)
        self.assertFalse(list(self.root.rglob("*.imported")))

    def test_exact_late_project_hit_selected_and_removed_match_not_substituted(self):
        project = self.project
        earlier = "".join(
            f"def a_report_{index}(value: int): return value\n" for index in range(100)
        )
        for remove in (False, True):
            self.other.write_text(
                earlier
                + 'def report(value: int):\n    """Daily summary."""\n    return value\n',
                encoding="utf-8",
            )
            project.search.setText("Daily summary")
            project.search_project.click()
            self.wait(project.isEnabled)
            self.assertEqual(project.items.count(), 1)
            if remove:
                self.other.write_text(earlier, encoding="utf-8")
            self.test.keyClick(project.items, self.key.Key_Return)
            self.wait(project.isEnabled)
            self.assertEqual(project.module, "other")
            if remove:
                self.assertIsNone(project.items.currentItem())
                self.assertIn("search result changed", project.status.text())
                self.assertFalse(project.trust.isVisible())
            else:
                self.assertEqual(project.items.currentRow(), 100)
                self.assertIn("other.report(value: int)", project.review.toPlainText())
                self.assertTrue(project.items.hasFocus())
            self.assertFalse(project.open_button.isEnabled())
            self.assertFalse(project.apps)
            self.assertFalse(list(self.root.rglob("*.imported")))

    def test_search_opens_the_only_exported_alias_after_explicit_trust(self):
        self.other.write_text(
            SOURCE + "\n__all__ = ['quote']\n",
            encoding="utf-8",
        )
        project = self.project
        project.search.setText("other.quote")
        project.search_project.click()
        self.wait(project.isEnabled)
        self.assertEqual(project.items.count(), 1)
        self.assertEqual(project.items.currentItem().function, "quote")
        self.test.keyClick(project.items, self.key.Key_Return)
        self.wait(project.isEnabled)
        self.assertEqual(project.module, "other")
        self.assertEqual(project.items.count(), 1)
        self.assertIn("other.quote", project.items.currentItem().text())
        detail = project.review.toPlainText()
        self.assertIn("alias (other.estimate)", detail)
        self.assertIn("only if you trust", detail)
        command = "hug ui other.quote --library-root . --trust-library"
        self.assertIn(command, detail.splitlines())
        self.assertNotIn("Browse only", project.status.text())
        self.assertTrue(project.trust.isVisible())
        self.assertFalse(project.trust.isChecked())
        self.assertFalse(project.open_button.isVisible())
        self.assertTrue(project.alias_button.isVisible())
        self.assertEqual(project.alias_button.text(), "Open quote")
        self.assertFalse(project.alias_button.isEnabled())
        self.assertFalse(list(self.root.rglob("*.imported")))

        project.trust.setFocus()
        self.test.keyClick(project.trust, self.key.Key_Space)
        self.test.keyClick(project.trust, self.key.Key_Tab)
        self.assertTrue(project.alias_button.hasFocus())
        self.test.keyClick(project.alias_button, self.key.Key_Space)
        self.wait(lambda: self.other.with_suffix(".ready").exists())
        self.assertIn("other", project.apps)
        self.assertEqual(
            self.other.with_suffix(".title").read_text(encoding="utf-8"), "Quote"
        )
        self.assertFalse(project.trust.isChecked())
        self.assertFalse(project.alias_button.isEnabled())
        self.assertFalse(self.other.with_suffix(".called").exists())
        self.other.with_suffix(".close").touch()
        self.wait(lambda: not project.apps)
        self.assertEqual(self.other.with_suffix(".draft").read_text(), "12")
        self.assertFalse(project.alias_button.isEnabled())
        self.other.with_suffix(".ready").unlink()
        subprocess.run(
            [HUG, *command.split()[1:]], cwd=self.root, check=True, timeout=15
        )
        self.assertEqual(self.other.with_suffix(".draft").read_text(), "12")
        self.assertFalse(self.other.with_suffix(".called").exists())

    def test_alias_is_separate_from_module_and_rechecks_selection(self):
        self.browse("other")
        project = self.project
        self.assertFalse(project.alias_button.isVisible())
        project.trust.setChecked(True)
        project.items.setCurrentRow(1)
        self.assertFalse(project.trust.isChecked())
        self.assertTrue(project.alias_button.isVisible())
        self.assertTrue(project.open_button.isVisible())
        project.trust.setChecked(True)
        self.other.write_text(SOURCE.replace("1.25", "4.50"), encoding="utf-8")
        project.alias_button.click()
        self.wait(project.isEnabled)
        self.assertIn("changed", project.status.text())
        self.assertFalse(project.apps)
        self.assertFalse(project.trust.isChecked())
        self.assertFalse(self.other.with_suffix(".imported").exists())
        self.assertEqual(project.items.currentItem().alias, "quote")
        project.trust.setChecked(True)
        project.items.setCurrentRow(0)
        self.assertFalse(project.alias_button.isVisible())
        self.assertFalse(project.open_button.isEnabled())

    def test_namespace_alias_explains_the_missing_package_without_offering_import(self):
        folder = self.root / "desk"
        folder.mkdir()
        (folder / "rates.py").write_text(
            SOURCE + "\n__all__ = ['quote']\n", encoding="utf-8"
        )
        self.project.fetch("desk.rates")
        self.wait(self.project.isEnabled)
        self.assertIn("__init__.py", self.project.review.toPlainText())
        self.assertNotIn("--trust-library", self.project.review.toPlainText())
        self.assertFalse(self.project.alias_button.isVisible())
        self.assertFalse(self.project.trust.isVisible())
        (folder / "__init__.py").touch()
        self.project.fetch("desk.rates")
        self.wait(self.project.isEnabled)
        self.assertTrue(self.project.alias_button.isVisible())
        self.assertFalse(self.project.trust.isChecked())
        self.assertFalse(list(self.root.rglob("*.imported")))

    def test_large_module_without_callable_reviews_keeps_module_action_separate(self):
        self.other.write_text(
            SOURCE + "".join(f"\ndef cost{i}(x: int): return x\n" for i in range(127)),
            encoding="utf-8",
        )
        self.browse("other")
        project = self.project
        project.search.setText("other.quote")
        self.assertIn("No individual launch review", project.review.toPlainText())
        self.assertNotIn("--trust-library", project.review.toPlainText())
        self.assertFalse(project.alias_button.isVisible())
        self.assertTrue(project.open_button.isVisible())
        project.trust.setChecked(True)
        self.assertFalse(project.alias_button.isEnabled())
        self.assertTrue(project.open_button.isEnabled())
        self.assertFalse(list(self.root.rglob("*.imported")))

    def test_alias_change_after_catalog_recheck_blocks_import(self):
        self.browse("other")
        project = self.project
        project.items.setCurrentRow(1)
        project.trust.setChecked(True)
        start = project.start_module

        def edit_then_launch():
            self.other.write_text(SOURCE.replace("1.25", "4.50"), encoding="utf-8")
            start()

        with patch.object(project, "start_module", edit_then_launch):
            project.alias_button.click()
            self.wait(project.isEnabled)
        self.wait(lambda: not project.apps)
        self.assertIn("Cannot open other", project.status.text())
        self.assertFalse(self.other.with_suffix(".imported").exists())

    def test_alias_requires_a_reviewed_local_public_scalar_form(self):
        for source in (
            "def f(data): return data",
            "def f(x: int, *, _actor): return x",
            "def f(x: int): raise NotImplementedError",
            "import hug\n@hug.cli()\ndef f(x: int): return x",
            "from parcel.local import estimate as f",
        ):
            with self.subTest(source=source):
                self.other.write_text(
                    source + "\nquote = f\n__all__ = ['quote']\n", encoding="utf-8"
                )
                self.project.fetch("other")
                self.wait(self.project.isEnabled)
                self.assertFalse(self.project.alias_button.isVisible())
                self.assertFalse(self.project.trust.isVisible())
                self.assertFalse(list(self.root.rglob("*.imported")))

    def test_project_never_browses_excluded_directories_through_reexports(self):
        package = self.root / "parcel"
        initializer = package / "__init__.py"
        for name in ("build", "dist", "node_modules", "environment"):
            folder = package / name
            folder.mkdir()
            if name == "environment":
                (folder / "pyvenv.cfg").touch()
            (folder / "__init__.py").write_text(
                "from pathlib import Path\nPath('excluded.imported').touch()\n"
                "def excluded_tool(x: int):\n    '''Excluded source marker.'''\n    return x\n",
                encoding="utf-8",
            )
            with initializer.open("a", encoding="utf-8") as imports:
                imports.write(f"from .{name} import excluded_tool as via_{name}\n")
        self.browse("parcel")
        project = self.project
        self.assertEqual(
            [m["name"] for m in project.catalog["modules"]], ["parcel.local"]
        )
        self.assertEqual([c["name"] for c in project.catalog["callables"]], ["ship"])
        self.assertNotIn("Excluded source marker", str(project.catalog))
        project.search.setText("excluded_tool")
        project.search_project.click()
        self.wait(project.isEnabled)
        self.assertEqual(project.items.count(), 0)
        self.assertFalse(list(self.root.rglob("*.imported")))

    def test_project_search_limits_are_visible(self):
        project = self.project
        project.search.setText("X" * 129)
        project.search_project.click()
        self.assertIn("128 printable", project.status.text())
        self.assertFalse(project.searching)
        (self.root / "bulk.py").write_text(
            "".join(f"def hit{n}(x: int): return x\n" for n in range(101)),
            encoding="utf-8",
        )
        project.search.setText("hit")
        project.search_project.click()
        self.wait(project.isEnabled)
        self.assertEqual(project.items.count(), 100)
        self.assertIn("Partial results", project.status.text())
        self.assertFalse(project.trust.isVisible())

    def test_no_project_matches_can_go_back_to_this_level(self):
        self.browse("parcel")
        project = self.project
        project.search.setText(" ")
        self.assertFalse(project.search_project.isEnabled())
        project.search.setText("absentword")
        project.search_project.click()
        self.wait(project.isEnabled)
        self.assertIn("No matching public functions", project.status.text())
        self.assertFalse(project.trust.isVisible())
        self.assertEqual(project.up.text(), "Back")
        project.up.click()
        self.wait(project.isEnabled)
        self.assertEqual(project.module, "parcel")
        self.assertEqual(project.items.count(), 2)
        self.assertEqual(project.up.text(), "Up")
        self.assertFalse(list(self.root.rglob("*.imported")))

    def test_repeat_search_after_no_matches_and_filter_existing_results(self):
        project = self.project
        project.search.setText("postage")
        project.search_project.click()
        self.wait(project.isEnabled)
        self.assertTrue(project.search_project.isEnabled())
        self.assertIn("Filter results", project.search.accessibleName())
        project.search.setText("parcel.local")
        self.assertEqual(project.items.currentItem().module, "parcel.local")
        project.search.setText("fresh")
        project.search_project.click()
        self.wait(project.isEnabled)
        self.assertEqual(project.items.count(), 0)
        self.assertTrue(project.search_project.isEnabled())
        (self.root / "fresh.py").write_text(SOURCE, encoding="utf-8")
        project.search_project.click()
        self.wait(project.isEnabled)
        self.assertEqual(project.items.currentItem().module, "fresh")
        self.assertFalse(project.trust.isVisible())
        self.assertFalse(list(self.root.rglob("*.imported")))

    def test_presentation_change_after_recheck_blocks_child_import(self):
        self.browse("other")
        start = self.project.start_module

        def edit_then_launch():
            self.other.with_suffix(".hug.toml").write_text(
                '[estimate]\ntitle = "New title"\n', encoding="utf-8"
            )
            start()

        with patch.object(self.project, "start_module", edit_then_launch):
            self.confirm()
        self.wait(lambda: not self.project.apps)
        self.assertIn("Cannot open other", self.project.status.text())
        self.assertFalse(self.other.with_suffix(".imported").exists())

    def test_unreviewable_root_still_allows_source_navigation(self):
        (self.root / "__init__.py").write_text(
            "raise AssertionError\n", encoding="utf-8"
        )
        self.browse("other")
        self.assertIn("other.estimate", self.project.review.toPlainText())
        self.assertFalse(self.project.open_button.isVisible())
        self.assertFalse(self.project.trust.isVisible())

    def test_broken_source_does_not_offer_launch(self):
        self.browse("broken")
        self.assertFalse(self.project.open_button.isVisible())
        self.assertIn("could not be resolved", self.project.status.text())

    def test_private_page_can_open_without_identifying_its_handler(self):
        self.other.write_text(
            '''
from pathlib import Path
import hug
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

__all__ = []
marker = Path(__file__).with_suffix(".imported")
marker.touch()

@hug.page("/")
def _private_dashboard():
    """Hidden documentation."""
    marker.with_suffix(".ready").touch()
    return hug.heading("Library")

QTimer.singleShot(500, QApplication.instance().quit)
''',
            encoding="utf-8",
        )
        self.browse("other")
        project = self.project
        self.assertEqual(project.catalog["module_capability"], "page")
        self.assertEqual(project.catalog["callables"], [])
        self.assertNotIn("_private_dashboard", str(project.catalog))
        self.assertNotIn("Hidden documentation", str(project.catalog))
        self.assertEqual(project.items.currentItem().text(), "Authored application")
        self.assertTrue(project.trust.isVisible())
        self.assertFalse(self.other.with_suffix(".imported").exists())
        self.confirm()
        self.wait(lambda: self.other.with_suffix(".ready").exists())
        self.wait(lambda: not project.apps)
        self.assertEqual(project.status.text(), "Closed other.")

    def test_browse_only_modules_do_not_offer_trust_or_launch(self):
        for source in (
            "def untyped(data): return data",
            "def unfinished(x: int): raise NotImplementedError",
            "def guarded(x: int, *, _actor): return x",
            "import hug\n@hug.cli()\ndef command(x: int): return x",
            "def plain(x: int): return x\nimport hug\n@hug.cli()\ndef command(): ...",
        ):
            with self.subTest(source=source):
                self.other.write_text(
                    'from pathlib import Path\nPath("imported").touch()\n' + source,
                    encoding="utf-8",
                )
                self.project.fetch("other")
                self.wait(lambda: self.project.isEnabled())
                self.assertEqual(
                    self.project.catalog["module_capability"], "unavailable"
                )
                self.assertNotIn("module_review", self.project.catalog)
                self.assertGreater(self.project.items.count(), 0)
                self.assertFalse(self.project.open_button.isVisible())
                self.assertFalse(self.project.trust.isVisible())
                self.assertFalse((self.root / "imported").exists())

    def test_failed_import_returns_to_source_without_leaking_exceptions(self):
        self.other.write_text(
            "raise RuntimeError('private failure')\n" + SOURCE, encoding="utf-8"
        )
        self.browse("other")
        self.confirm()
        self.wait(lambda: not self.project.apps)
        self.assertIn("Cannot open other", self.project.status.text())
        self.assertNotIn("private failure", self.project.status.text())
        self.assertTrue(self.project.trust.isEnabled())
        self.assertFalse(self.project.trust.isChecked())

    def test_file_removed_between_browse_and_open_does_not_import_sibling(self):
        self.browse("other")
        self.other.unlink()
        self.confirm()
        self.assertFalse(self.project.apps)
        self.assertFalse(self.project.trust.isVisible())
        self.assertFalse(list(self.root.rglob("*.imported")))

    def test_module_windows_retain_drafts_and_never_submit_on_navigation(self):
        self.browse("other")
        self.confirm()
        self.wait(lambda: self.other.with_suffix(".ready").exists())
        self.assertFalse(self.local.with_suffix(".imported").exists())
        self.assertFalse(self.window.close())
        self.project.up.click()
        self.wait(lambda: self.project.isEnabled())
        self.browse("parcel")
        self.browse("parcel.local · source")
        self.confirm()
        self.wait(lambda: self.local.with_suffix(".ready").exists())
        self.assertEqual(set(self.project.apps), {"parcel.local", "other"})
        self.release()
        self.wait(lambda: not self.project.apps)
        for module in (self.local, self.other):
            self.assertEqual(module.with_suffix(".draft").read_text(), "12")
            self.assertFalse(module.with_suffix(".called").exists())
        self.assertTrue(self.window.close())


OBSERVER = """
from pathlib import Path
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication
from time import monotonic

app = QApplication([])

# Connecting a Python callback in sitecustomize can crash PySide 6.11 on 3.15.
class Observer(QObject):
    def timerEvent(self, event):
        for window in app.topLevelWidgets():
            if window.isVisible():
                browser = window.widget()
                if browser.isEnabled() and browser.search.hasFocus() and browser.items.count() == 2:
                    Path('focused').touch()
                    app.quit()
                    return
        if monotonic() >= deadline:
            app.quit()

deadline = monotonic() + 5
observer = Observer()
observer.startTimer(25)
"""


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "requires hug[native]")
class ProjectLaunch(unittest.TestCase):
    def test_disconnected_cli_starts_focused_without_importing_local_json(self):
        # Install the observer only in a temporary interpreter. Importing any
        # project code to schedule a Qt callback would defeat this test.
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = temp / "tools"
        root.mkdir()
        for name in ("json", "other"):
            (root / f"{name}.py").write_text(
                "from pathlib import Path\nPath('imported').touch()\n"
                "def quote(value: int): return value\n",
                encoding="utf-8",
            )
        observer = temp / "observer"
        venv.EnvBuilder(with_pip=False).create(observer)
        paths = sysconfig.get_paths(
            scheme="venv", vars={"base": str(observer), "platbase": str(observer)}
        )
        python = Path(paths["scripts"]) / (
            "python.exe" if os.name == "nt" else "python"
        )
        libraries = [sysconfig.get_path(k) for k in ("purelib", "platlib")]
        # A system-site-packages venv can get Qt from outside its own libraries.
        for package in ("PySide6", "shiboken6"):
            parent = str(Path(importlib.util.find_spec(package).origin).parents[1])
            if parent not in libraries:
                libraries.append(parent)
        (Path(paths["purelib"]) / "sitecustomize.py").write_text(
            f"import sys\nsys.path.extend({libraries!a})\n" + OBSERVER, encoding="utf-8"
        )
        with server_process(
            [HUG, "ui", "."],
            cwd=root,
            env=dict(os.environ, HUG_PYTHON=str(python), QT_QPA_PLATFORM="offscreen"),
            output=Path(os.devnull),
            errors=temp / "errors",
        ) as process:
            self.assertEqual(process.wait(timeout=20), 0)
        self.assertFalse((root / "imported").exists())
        self.assertTrue((root / "focused").exists(), (temp / "errors").read_bytes())

"""The terminal launcher reviews the current picker without importing the project."""

import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import Mock, patch

from hug._explorer import Explorer
from hug._tui_explorer import Library


class TerminalLauncher(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.app = Library(Explorer("math.sqrt"))
        self.screen = Mock(index=0, top=0)
        self.browser = self.app.browser

    def test_starter_saved_across_catalog_switch_but_not_another_session(self):
        s = self.screen
        s.dialog.return_value = s.confirm.return_value = True
        self.app.projects(s, True)
        self.assertIn("Saved hello_hug.py", s.message)
        self.assertEqual(
            self.browser.launcher.saved, [{"module": "hello_hug", "name": "greet"}]
        )
        s.choose.return_value = 0
        self.app.launcher(s)
        self.assertIs(self.app.browser, self.browser)
        self.assertFalse(Library(Explorer()).browser.launcher.saved)
        self.browser.review(s, "hello_hug", "greet")
        lines = s.dialog.call_args.args[1]
        self.assertIn("hug tui hello_hug.py:greet", lines)
        self.assertIn("hug inspect hello_hug.py:greet --types", lines)
        self.browser.review(s, "hello_hug")
        self.assertIn("hug tui hello_hug.py", s.dialog.call_args.args[1])
        Path("hello_hug.py").write_text("def changed(): pass")
        self.browser.review(s, "hello_hug", "greet")
        self.assertIn("Selection unavailable", str(s.dialog.call_args))
        self.assertNotIn("hug tui", str(s.dialog.call_args))

    def test_search_nested_preview_refresh_and_escape_preserve_the_form(self):
        s = self.screen
        self.app.values = {"x": "81"}
        Path("hidden.py").write_text("def quote(): pass")
        Path("hug.layout.toml").write_text('[project]\nexcluded_modules=["hidden.py"]')
        Path("shop").mkdir()
        Path("shop/__init__.py").write_text('open("parent", "w")')
        source = Path("shop/cart.py")
        source.write_text('''open("imported", "w")
def quote(weight: int, count: int = 2):
    """Estimate postage.
    >>> quote(123)
    99999
    """
    open("ran", "w")
    return weight * count
''')

        def navigate(browser):
            s.index, s.top = 3, 1
            browser.enter(s, {"module": "shop", "name": ""})
            self.assertEqual(browser.data["modules"], ["shop.cart"])
            s.ask.return_value = "quote"
            browser.search(s)
            (item,) = browser.data["matches"]
            self.assertEqual(item["module"], "shop.cart")
            browser.review(s, item["module"], item["name"])
            lines = s.dialog.call_args.args[1]
            self.assertIn("Estimate postage.", lines)
            self.assertIn("count · int · optional · Default 2", lines)
            self.assertIn('{"weight": 123}', lines)
            self.assertNotIn("99999", str(lines))
            self.assertIn("hug inspect shop/cart.py:quote --types", lines)
            self.assertIn("hug tui --project-browser . --package shop", lines)
            self.assertNotIn("hug tui shop/cart.py:quote", lines)
            source.write_text(source.read_text().replace("int = 2", "int = 3"))
            browser.review(s, "shop.cart", "quote")
            self.assertIn(
                "count · int · optional · Default 3", s.dialog.call_args.args[1]
            )
            source.unlink()
            browser.refresh()
            self.assertFalse(browser.data["matches"])
            browser.back(s)
            self.assertEqual(browser.location["module"], "shop")
            browser.back(s)
            self.assertEqual((s.index, s.top), (3, 1))

        with (
            patch("hug.tui.Screen") as screen,
            patch.object(self.app.explorer, "request") as request,
        ):
            screen.return_value.loop.side_effect = navigate
            self.app.projects(s, False)
            request.assert_not_called()
        self.assertFalse(any(Path(n).exists() for n in ("parent", "imported", "ran")))
        self.assertEqual(self.browser.recent, ["shop"])
        self.assertEqual(self.browser.data, {})
        self.assertEqual(self.browser.location, {})
        self.assertEqual(self.app.values, {"x": "81"})
        s.confirm.assert_not_called()

    def test_documentation_and_explicit_launch_do_not_read_the_project(self):
        with patch("hug._launcher.catalog") as catalog:
            app = Library(Explorer("math.sqrt"))
            self.assertEqual(app.title, "math.sqrt")
            self.screen.choose.return_value = 5
            app.launcher(self.screen)
            self.assertIn("hug docs --manual", self.screen.dialog.call_args.args[1])
            catalog.assert_not_called()

    def test_editable_examples_never_run_and_cancel_keeps_the_form(self):
        s = self.screen
        self.app.values = {"x": "81"}
        s.choose.side_effect = [6, 1]
        s.confirm.return_value = False
        self.app.launcher(s)
        self.assertEqual(self.app.title, "math.sqrt")
        self.assertEqual(self.app.values, {"x": "81"})
        s.confirm.return_value = True
        original = Explorer.request
        actions = []

        def observe(explorer, message):
            actions.append(message["action"])
            return original(explorer, message)

        with patch.object(Explorer, "request", observe):
            for index, (target, field, value) in enumerate(
                [
                    ("math.sqrt", "x", "144"),
                    ("datetime.date", "day", "29"),
                    ("statistics.mean", "data", "[10, 20, 30]"),
                    ("collections.Counter", "iterable", "aba"),
                    ("pathlib.PurePath", "args", '["reports", "trial.csv"]'),
                ]
            ):
                s.choose.side_effect = [6, index]
                self.app.launcher(s)
                self.assertEqual(self.app.title, target)
                self.assertEqual(self.app.values[field], value)
                self.assertFalse(self.app.reply)
        self.assertEqual(set(actions), {"inventory", "describe"})

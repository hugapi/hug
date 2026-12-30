"""A fresh receiver and its method are two independently bound Python calls."""

import gc
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _installed, _installed_call, _library_cli, _library_service


class LibraryBinding(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.enterContext(patch.object(_installed, "_roots", return_value=(root,)))
        self.enterContext(patch.dict("os.environ", HUG_STUB_PATH=""))
        self.enterContext(patch.object(sys, "path", [str(root), *sys.path]))
        self.enterContext(patch.dict(sys.modules))
        self.source = root / "bindingfixture.py"
        self.source.write_text("""
class Parser:
    def __init__(self, sep: str = '/'):
        self.sep = sep
    def split(self, text: str, /, limit: int = -1):
        return text.split(self.sep, limit)

class Label:
    def __init__(self, title: str, /, mark: str = '!'):
        self.title = title + mark
    def join(self, first: str, second: str, *, end: str = '.'):
        return self.title + first + second + end
""")

    def invoke(self, form, values):
        return _installed_call._invoke("bindingfixture", form["origin"], form, values)

    def test_isolated_catalog_restores_collection_before_import_and_on_failure(self):
        self.source.write_text(
            "import gc\nstate = gc.isenabled()\ndef enabled(): return state\n"
        )
        _, form = _library_cli.describe("bindingfixture.enabled")
        self.enterContext(patch.object(_installed_call, "__name__", "__main__"))
        self.addCleanup(gc.enable if gc.isenabled() else gc.disable)
        for enabled in (True, False):
            (gc.enable if enabled else gc.disable)()
            with (
                patch.object(
                    _installed, "describe", side_effect=ValueError("bad catalog")
                ),
                self.assertRaisesRegex(ValueError, "bad catalog"),
            ):
                self.invoke(form, {})
            self.assertEqual(gc.isenabled(), enabled)
            sys.modules.pop("bindingfixture", None)
            self.assertEqual(self.invoke(form, {}), enabled)
            self.assertEqual(gc.isenabled(), enabled)

    def test_minimum_call_agrees_across_form_cli_and_service(self):
        target = "bindingfixture.Parser.split"
        _, form = _library_cli.describe(target)
        fields = form["parameters"]
        self.assertEqual([p["name"] for p in fields], ["text", "new.sep", "limit"])
        with self.assertRaisesRegex(ValueError, "trust-library"):
            _library_service.select(target, trusted=False)
        _, signature, _ = _library_service.select(target, trusted=True)
        self.assertEqual(list(signature.parameters), ["text", "new_sep", "limit"])
        self.assertNotIn("bindingfixture", sys.modules)
        values = _library_cli._inputs(fields, ["red/blue"])
        self.assertEqual(values, {"text": "red/blue"})
        self.assertEqual(self.invoke(form, values), ["red", "blue"])
        for words in (["--new.sep", "-", "a-b-c", "1"], ["-", "a-b-c", "1"]):
            with self.subTest(words=words):
                values = _library_cli._inputs(fields, words)
                self.assertEqual(self.invoke(form, values), ["a", "b-c"])

    def test_required_receiver_and_method_inputs_retain_their_own_order(self):
        _, form = _library_cli.describe("bindingfixture.Label.join")
        fields = form["parameters"]
        self.assertEqual(
            [p["name"] for p in fields],
            ["new.title", "first", "second", "new.mark", "end"],
        )
        with self.assertRaisesRegex(ValueError, "second is required"):
            self.invoke(form, {"new.title": "Hi", "first": "a"})
        self.assertNotIn("bindingfixture", sys.modules)
        for words, expected in (
            (["Hi", "a", "b"], "Hi!ab."),
            (["Hi", "?", "a", "b", "--end", "/"], "Hi?ab/"),
        ):
            with self.subTest(words=words):
                self.assertEqual(
                    self.invoke(form, _library_cli._inputs(fields, words)), expected
                )

    def test_inherited_numeric_constructor_and_method(self):
        self.source.write_text("""
class Count(int):
    def add(self, amount: int): return self + amount
class Rate(float): pass
""")
        raw = _installed.describe("bindingfixture", use_stubs=False)
        self.assertTrue(
            next(s for s in raw["symbols"] if s["name"] == "Count")["reason"]
        )
        _, count = _library_cli.describe("bindingfixture.Count")
        _, rate = _library_cli.describe("bindingfixture.Rate")
        _, add = _library_cli.describe("bindingfixture.Count.add")
        self.assertNotIn("bindingfixture", sys.modules)
        self.assertEqual(count["constructor"], "builtins.int")
        self.assertEqual(count["variants"][1]["line"], 2)
        self.assertEqual(self.invoke(count, {}), 0)
        self.assertEqual(self.invoke(count, {"x": "12"}), 12)
        self.assertEqual(
            self.invoke({**count, **count["variants"][1]}, {"x": "ff", "base": "16"}),
            255,
        )
        self.assertEqual(self.invoke(rate, {"x": "2.5"}), 2.5)
        self.assertEqual(self.invoke(add, {"new.x": "3", "amount": "4"}), 7)
        changed = dict(count, parameters=[dict(count["parameters"][0], name="other")])
        with self.assertRaises(_installed_call._ReviewError):
            self.invoke(changed, {"other": "12"})

    def test_unverified_numeric_base_stays_unavailable(self):
        for source in (
            "int = object\nclass Count(int): pass",
            "class Count(int, metaclass=type): pass",
            "class Count(int): __new__ = int.__new__",
            "class Count(int): __init__ = object.__init__",
            "class Parent(int): pass\nclass Count(Parent): pass",
            "@decorate\nclass Count(int): pass",
        ):
            with self.subTest(source=source):
                self.source.write_text(source)
                _, form = _library_cli.describe("bindingfixture.Count")
                self.assertTrue(form["reason"])
        self.assertNotIn("bindingfixture", sys.modules)

    def test_live_numeric_slot_change_stops_before_construction(self):
        self.source.write_text("""
class Count(int): pass
def replacement(self, value): raise AssertionError("must not call")
Count.__init__ = replacement
""")
        _, form = _library_cli.describe("bindingfixture.Count")
        self.assertFalse(form["reason"])
        with self.assertRaises(_installed_call._ReviewError):
            self.invoke(form, {"x": "4"})

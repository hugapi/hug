"""A fresh receiver and its method are two independently bound Python calls."""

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

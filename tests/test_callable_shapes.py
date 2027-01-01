"""Static installed forms and approved local object calls agree on inputs."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._explorer import _form
from hug._explorer_call import _arguments
from hug._object_description import describe
from hug._objects import ObjectSession, StaleSource

from hug import _installed


class CallableShapes(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(_installed, "_roots", return_value=(root,)))
        self.enterContext(patch.object(sys, "path", [str(root), *sys.path]))
        self.enterContext(patch.dict("os.environ", HUG_STUB_PATH=""))
        self.module = "shape_fixture"
        self.addCleanup(sys.modules.pop, self.module, None)
        self.file = root / (self.module + ".py")
        self.session = ObjectSession()

    def controls(self, name):
        catalog = _installed.describe(self.module)
        symbols = {s["name"]: s for s in catalog["symbols"]}
        form = _form(self.module, symbols[name], symbols, external=True)
        self.assertNotIn(self.module, sys.modules)
        return form["parameters"]

    def test_inherited_alias_preserves_text_and_validates_json(self):
        self.file.write_text("""
from typing import TypeAlias
Code: TypeAlias = str
Counts: TypeAlias = list[int]
class Base:
    def label(self, code: Code = "none", /, *, counts: Counts):
        return code + ":" + str(sum(counts))
class Shop(Base):
    pass
""")
        fields = self.controls("Shop.label")
        self.assertEqual([f["control"] for f in fields], ["text", "json"])
        s = self.session
        token = s.call(self.module, "Shop", [], {}, approval="once")
        form = describe(s, {"token": token, "name": "label"})
        self.assertEqual(form["parameters"], fields)
        with self.assertRaisesRegex(ValueError, "counts"):
            _arguments(form["parameters"], {"counts": "oops"})
        for values, result in [
            ({"counts": "[2,3]"}, "none:5"),
            ({"code": "false", "counts": "[2]"}, "false:2"),
        ]:
            args, kwargs = _arguments(form["parameters"], values)
            call = s.invoke(
                token, "label", args, kwargs, approval="once", revision=form["revision"]
            )
            self.assertEqual(s.value(call), result)

    def test_matching_stub_supplies_hints_only_and_changes_require_review(self):
        self.file.write_text("""
class Base:
    def label(self, code="42", /, *, copies=1):
        return code * copies
class Shop(Base):
    pass
""")
        stub = self.file.with_suffix(".pyi")
        stub.write_text("""
class Base:
    def label(self, code: object = ..., /, *, copies: int = ...) -> object: ...
class Shop(Base):
    def label(self, code: str = ..., /, *, copies: int = ...) -> str: ...
""")
        fields = self.controls("Shop.label")
        s = self.session
        token = s.call(self.module, "Shop", [], {}, approval="once")
        selection = {"token": token, "name": "label"}
        form = describe(s, selection)
        self.assertEqual([p["control"] for p in fields], ["text", "integer"])
        self.assertEqual(
            [p["control"] for p in form["parameters"]], ["text", "integer"]
        )
        self.assertEqual([p["default"] for p in form["parameters"]], ["'42'", "1"])
        with self.assertRaises(PermissionError):
            s.invoke(token, "label", [], {})
        args, kwargs = _arguments(form["parameters"], {"code": "42", "copies": "2"})
        result = s.invoke(
            token, "label", args, kwargs, approval="session", revision=form["revision"]
        )
        self.assertEqual(s.value(result), "4242")
        stub.write_text(stub.read_text().replace("code: str", "code: int"))
        with self.assertRaises(StaleSource):
            s.invoke(token, "label", [], {}, approval="once", revision=form["revision"])
        self.assertFalse(describe(s, selection)["has_grant"])
        self.assertEqual(len(s.history()), 2)

    def test_conflicting_or_unrelated_declarations_keep_source_controls(self):
        self.file.write_text("""
def explode():
    raise AssertionError("evaluated an annotation")
class Other:
    def borrowed(self, code):
        raise AssertionError("invoked a method")
class Shop:
    borrowed = Other.borrowed
    def label(self, code: str, /, *, extra: 'explode()' = None):
        return code
    def required(self, code):
        return code
""")
        self.file.with_suffix(".pyi").write_text("""
class Shop:
    def borrowed(self, code: int): ...
    def label(self, code: int, /, *, extra: int = ...): ...
    def required(self, code: int = ...): ...
""")
        s = self.session
        token = s.call(self.module, "Shop", [], {}, approval="once")
        for name, expected in [
            ("label", ["text", "auto"]),
            ("required", ["auto"]),
            ("borrowed", ["auto"]),
        ]:
            with self.subTest(method=name):
                form = describe(s, {"token": token, "name": name})
                self.assertEqual([p["control"] for p in form["parameters"]], expected)
        self.assertEqual(len(s.history()), 1)

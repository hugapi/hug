"""A base stub may refine an existing installed form without creating calls."""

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

SOURCE = """
class Base:
    def __init__(self, code="42", /, *, copies=1):
        self.text = code * copies
    def label(self, code="42", /, *, copies=1):
        return code * copies
class Shop(Base):
    pass
"""
STUB = """
Code = str
class Base:
    def __init__(self, code: Code = ..., /, *, copies: int = ...) -> None: ...
    def label(self, code: Code = ..., /, *, copies: int = ...) -> str: ...
"""


class InheritedInputs(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(_installed, "_roots", return_value=(root,)))
        self.enterContext(patch.object(sys, "path", [str(root), *sys.path]))
        self.enterContext(patch.dict("os.environ", HUG_STUB_PATH=""))
        self.module = "inherited_fixture"
        self.addCleanup(sys.modules.pop, self.module, None)
        self.file = root / (self.module + ".py")
        self.stub = self.file.with_suffix(".pyi")
        self.file.write_text(SOURCE)
        self.stub.write_text(STUB)

    def catalog(self, **options):
        items = _installed.describe(self.module, **options)
        self.assertNotIn(self.module, sys.modules)
        return {s["name"]: s for s in items["symbols"]}

    def test_constructor_and_method_preserve_text_after_approval(self):
        catalog = self.catalog()
        self.assertEqual(catalog["Shop"]["returns"], "Shop")
        self.assertEqual(catalog["Shop.label"]["method_owner"], "Base")
        fields = _form(self.module, catalog["Shop.label"], catalog, external=True)[
            "parameters"
        ]
        self.assertEqual([f["control"] for f in fields], ["text", "integer"] * 2)
        session = ObjectSession()
        constructor = describe(session, {"module": self.module, "name": "Shop"})
        with self.assertRaises(PermissionError):
            session.call(self.module, "Shop", [], {})
        self.assertNotIn(self.module, sys.modules)
        values = {"code": "42", "copies": "2"}
        args, kwargs = _arguments(constructor["parameters"], values)
        token = session.call(
            self.module,
            "Shop",
            args,
            kwargs,
            approval="once",
            revision=constructor["revision"],
        )
        self.assertEqual(session.value(token).text, "4242")
        selection = {"token": token, "name": "label"}
        method = describe(session, selection)
        params = method["parameters"]
        self.assertEqual([p["default"] for p in params], ["'42'", "1"])
        with self.assertRaisesRegex(ValueError, "copies"):
            _arguments(params, {"copies": "lots"})
        for inputs, expected in [({}, "42"), (values, "4242")]:
            args, kwargs = _arguments(params, inputs)
            result = session.invoke(
                token,
                "label",
                args,
                kwargs,
                approval="session",
                revision=method["revision"],
            )
            self.assertEqual(session.value(result), expected)
        self.stub.write_text(STUB.replace("Code = str", "Code = int"))
        with self.assertRaises(StaleSource):
            session.invoke(
                token, "label", [], {}, approval="once", revision=method["revision"]
            )
        self.assertFalse(describe(session, selection)["has_grant"])

    def test_child_in_stub_and_explicit_override(self):
        self.stub.write_text(STUB + "class Shop(Base): ...\n")
        self.assertEqual(self.catalog()["Shop.label"]["source"], "adjacent")
        self.stub.write_text(
            STUB
            + """
class Shop(Base):
    def label(self, code: int = ..., /, *, copies: int = ...) -> int: ...
"""
        )
        self.assertEqual(
            self.catalog()["Shop.label"]["parameters"][0]["annotation"], "int"
        )

    def test_skip_ambiguous_or_conflicting_evidence(self):
        for source, stub in [
            (SOURCE, STUB.replace("copies: int = ...", "copies: int")),
            (SOURCE, STUB.replace("code:", "other:")),
            (SOURCE, STUB.replace("    def", "    @custom\n    def")),
            (SOURCE.replace("    def", "    @custom\n    def"), STUB),
            (SOURCE.replace('code="42"', "code: int=42"), STUB),
            (SOURCE.replace("class Base:", "@custom\nclass Base:"), STUB),
            (SOURCE + "Base = choose()\n", STUB),
            (SOURCE.replace("class Base:", "class Base(metaclass=Meta):"), STUB),
            (
                SOURCE.replace(
                    "class Base:", "class Base:\n    __init_subclass__ = hook"
                ),
                STUB,
            ),
            (SOURCE.replace("    pass", "    __new__ = allocate"), STUB),
            (SOURCE, STUB + STUB.partition("class Base:")[2]),
            (SOURCE, STUB + "class Shop(Other): ...\n"),
            (SOURCE, STUB + "class Shop(Base):\n    def label(self, other): ...\n"),
        ]:
            with self.subTest(source=source, stub=stub):
                self.file.write_text(source)
                self.stub.write_text(stub)
                symbols = self.catalog()
                if "@custom\nclass Base" in source or "metaclass" in source:
                    self.assertNotIn("Shop.label", symbols)
                else:
                    self.assertEqual(symbols["Shop.label"]["source"], "source")
                if "class Shop(Base)" not in stub:
                    self.assertEqual(symbols["Shop"]["source"], "source")

    def test_no_new_selection_or_stub_only_method(self):
        self.assertEqual(self.catalog(use_stubs=False)["Shop"]["source"], "source")
        self.stub.write_text(STUB + "    def extra(self, code: str): ...\n")
        self.assertNotIn("Shop.extra", self.catalog())
        self.file.write_text(SOURCE.replace("    pass", "    label = choose()"))
        self.assertFalse(self.catalog()["Shop.label"]["signature"])

    def test_conditional_constructor_shadow_drops_inherited_form(self):
        for slot in ("__init__", "__new__"):
            self.file.write_text(
                SOURCE.replace(
                    "    pass", f"    if enabled:\n        {slot} = choose()"
                )
                + "class Branch(Shop): pass\n"
            )
            for stub in (
                "",
                STUB,
                STUB + "class Shop(Base): ...\nclass Branch(Shop): ...\n",
            ):
                with self.subTest(slot=slot, stub=stub):
                    self.stub.write_text(stub)
                    catalog = self.catalog()
                    self.assertTrue(catalog["Base"]["signature"])
                    for name in ("Shop", "Branch"):
                        self.assertFalse(catalog[name]["signature"])
                        self.assertEqual(catalog[name]["parameters"], [])
                        self.assertIn("wrapper", catalog[name]["reason"])
                        form = _form(
                            self.module,
                            catalog[name + ".label"],
                            catalog,
                            external=True,
                        )
                        self.assertIn("constructor", form["reason"])
                    self.assertNotIn(self.module, sys.modules)

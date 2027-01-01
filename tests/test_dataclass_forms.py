"""Constructor evidence must agree across installed and private object forms."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._explorer_call import _arguments
from hug._object_description import describe
from hug._objects import ObjectSession, StaleSource

from hug import _installed


class DataclassForms(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(_installed, "_roots", return_value=(root,)))
        self.enterContext(patch.object(sys, "path", [str(root), *sys.path]))
        self.enterContext(patch.dict("os.environ", HUG_STUB_PATH=""))
        self.module = "parcel_fixture"
        self.addCleanup(sys.modules.pop, self.module, None)
        self.file = root / (self.module + ".py")
        self.session = ObjectSession()

    def form(self, name):
        symbol = next(
            item
            for item in _installed.describe(self.module)["symbols"]
            if item["name"] == name
        )
        form = describe(self.session, {"module": self.module, "name": name})
        self.assertEqual(form["signature"], symbol["signature"])
        self.assertNotIn(self.module, sys.modules)
        return form

    def test_generated_initializer(self):
        self.check_parcel(stubbed=False)

    def test_generated_initializer_with_adjacent_signature(self):
        self.check_parcel(stubbed=True)

    def check_parcel(self, *, stubbed):
        self.file.write_text("""
from dataclasses import dataclass, field
@dataclass
class Parcel:
    units: int
    label: str = 'none'
    express: bool = field(default=True, kw_only=True)
""")
        stub = self.file.with_suffix(".pyi")
        if stubbed:
            stub.write_text("""
class Parcel:
    def __init__(self, units: int, label: str = ..., *, express: bool = ...) -> None: ...
""")
        form = self.form("Parcel")
        fields = form["parameters"]
        self.assertEqual([p["control"] for p in fields], ["integer", "text", "boolean"])
        self.assertEqual(fields[-1]["kind"], "KEYWORD_ONLY")
        self.assertEqual(fields[-1]["default"], "..." if stubbed else "True")
        with self.assertRaisesRegex(ValueError, "units"):
            _arguments(fields, {})
        s = self.session
        with self.assertRaises(PermissionError):
            s.call(self.module, "Parcel", [3], {})
        self.assertNotIn(self.module, sys.modules)
        for values, expected in [
            ({"units": "3"}, (3, "none", True)),
            ({"units": "3", "label": "false", "express": "false"}, (3, "false", False)),
        ]:
            args, kwargs = _arguments(fields, values)
            token = s.call(
                self.module,
                "Parcel",
                args,
                kwargs,
                approval="once",
                revision=form["revision"],
            )
            parcel = s.value(token)
            self.assertEqual((parcel.units, parcel.label, parcel.express), expected)
        if stubbed:
            stub.write_text(stub.read_text().replace("label: str", "label: int"))
        else:
            self.file.write_text(
                self.file.read_text().replace("default=True", "default=False")
            )
        with self.assertRaises(StaleSource):
            s.call(
                self.module,
                "Parcel",
                [3],
                {},
                approval="once",
                revision=form["revision"],
            )

    def test_explicit_initializer_takes_priority_over_fields(self):
        self.file.write_text("""
from dataclasses import dataclass
@dataclass
class Parcel:
    units: int
    def __init__(self, *, code: str):
        self.units = len(code)
""")
        fields = self.form("Parcel")["parameters"]
        args, kwargs = _arguments(fields, {"code": "false"})
        self.assertEqual((args, kwargs), ([], {"code": "false"}))
        token = self.session.call(self.module, "Parcel", args, kwargs, approval="once")
        self.assertEqual(self.session.value(token).units, 5)

    def test_ambiguous_declarations_do_not_guess_inputs(self):
        self.file.write_text("""
from dataclasses import dataclass, field
from dataclasses import dataclass as alias
def decorate(cls):
    raise AssertionError("decorator executed")
@dataclass(init=False)
class Disabled:
    units: int
@dataclass
class Factory:
    tags: list[str] = field(default_factory=list)
@dataclass
class Child(Factory):
    units: int = 1
@decorate
@dataclass
class Wrapped:
    units: int
@alias
class Renamed:
    units: int
""")
        for name in ("Disabled", "Factory", "Child", "Wrapped", "Renamed"):
            with self.subTest(name=name):
                form = self.form(name)
                self.assertTrue(form["reason"])
                self.assertEqual(form["parameters"], [])

    def test_keyword_only_order_and_required_fields(self):
        self.file.write_text("""
import dataclasses
@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Parcel:
    label: str = "default"
    units: int = dataclasses.field(kw_only=False)
    express: bool
    def report(self):
        return self.label
""")
        fields = self.form("Parcel")["parameters"]
        self.assertEqual([p["name"] for p in fields], ["units", "label", "express"])
        with self.assertRaisesRegex(ValueError, "express"):
            _arguments(fields, {"units": "1"})
        args, kwargs = _arguments(fields, {"units": "1", "express": "false"})
        self.assertEqual((args, kwargs), ([1], {"express": False}))
        token = self.session.call(self.module, "Parcel", args, kwargs, approval="once")
        self.assertEqual(self.session.value(token).label, "default")

    def test_unsupported_field_abandons_the_entire_form(self):
        for field in (
            "label: str = field(default_factory=str)",
            "label: str = field(init=False, default='none')",
            "label: str = field(default=compute())",
            "label: str = field(kw_only=flag)",
            "label: ClassVar[str] = 'none'",
            "label: InitVar[str]",
            "label: Code",
            "label: str = 42",
            "_private: int",
            "password: str",
            "cookie: str",
            "units: int",
            "field: int",
            "def field(self): pass",
        ):
            with self.subTest(field=field):
                self.file.write_text(f"""
from dataclasses import dataclass, field, InitVar
from typing import ClassVar
Code = str
@dataclass
class Parcel:
    units: int
    {field}
""")
                self.assertTrue(self.form("Parcel")["reason"])

    def test_unverified_imports_and_shadowed_names(self):
        for imports in (
            "from elsewhere import dataclass",
            "from .dataclasses import dataclass",
            "from dataclasses import dataclass\ndataclass = wrap",
            "from dataclasses import dataclass\nint = str",
            "import dataclasses as dc\ndataclass = dc.dataclass",
            "from dataclasses import dataclass\nfrom elsewhere import *",
        ):
            with self.subTest(imports=imports):
                self.file.write_text(f"""
{imports}
@dataclass
class Parcel:
    units: int
""")
                self.assertTrue(self.form("Parcel")["reason"])

    def test_class_alias_does_not_inherit_inference(self):
        self.file.write_text("""
from dataclasses import dataclass
@dataclass
class Parcel:
    units: int
Alias = Parcel
""")
        self.assertTrue(self.form("Parcel")["signature"])
        self.assertTrue(self.form("Alias")["reason"])

    def test_false_default_and_omitted_positional_gap(self):
        self.file.write_text("""
from dataclasses import dataclass, field
@dataclass()
class Parcel:
    express: bool = field(default=False)
    units: int = 2
""")
        fields = self.form("Parcel")["parameters"]
        self.assertEqual(fields[0]["default"], "False")
        args, kwargs = _arguments(fields, {"units": "5"})
        self.assertEqual((args, kwargs), ([], {"units": 5}))
        token = self.session.call(self.module, "Parcel", args, kwargs, approval="once")
        self.assertIs(self.session.value(token).express, False)

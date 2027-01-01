"""Class aliases need a concrete source declaration and the same live object."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._explorer import _form

from hug import _installed, _installed_call


class InstalledAliases(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.package = root / "aliasfixture"
        self.package.mkdir()
        self.enterContext(patch.object(_installed, "_roots", return_value=(root,)))
        self.enterContext(patch.dict("os.environ", HUG_STUB_PATH=""))
        self.enterContext(patch.object(sys, "path", [str(root), *sys.path]))
        self.enterContext(patch.dict(sys.modules))

    def describe(self, source, core=None):
        (self.package / "__init__.py").write_text(source)
        if core:
            (self.package / "_core.py").write_text(core)
        self.data = _installed.describe("aliasfixture")
        self.assertNotIn("aliasfixture", sys.modules)
        return {s["name"]: s for s in self.data["symbols"]}

    def invoke(self, symbol, **values):
        form = _form("aliasfixture", symbol, {}, external=True)
        return _installed_call._invoke(
            "aliasfixture",
            self.data["origin"],
            dict(form, revision=self.data["revision"]),
            values,
        )

    def test_bad_input_reports_field_before_import(self):
        symbols = self.describe("""
raise AssertionError("must not import")
def label(count: int): return count
""")
        with self.assertRaisesRegex(
            _installed_call._ReviewError, "^count — enter an integer$"
        ):
            self.invoke(symbols["label"], count="private")
        self.assertNotIn("aliasfixture", sys.modules)

    def test_local_alias_keeps_export_boundary_and_python_default(self):
        symbols = self.describe("""
__all__ = ['Alias']
class Box:
    def __init__(self, count: int, /, _scale=2):
        self.value = count * _scale
Alias = Box
""")
        self.assertEqual(list(symbols), ["Alias"])
        alias = symbols["Alias"]
        self.assertEqual(alias["original"], "Box")
        self.assertNotIn("_scale", str(alias))
        self.assertEqual(self.invoke(alias, count="3").value, 6)

    def test_imported_holder_and_version_selected_overloads(self):
        symbols = self.describe(
            """
from typing import TypeAlias
from ._core import Registry as Holder, Box
__all__ = ['Alias', 'Direct']
Alias: TypeAlias = Holder.Item
Direct = Box
""",
            """
import sys
from typing import TYPE_CHECKING, overload
class Parent:
    def __init__(self, value): self.value = value
class Other: pass
class Box(Parent, Other):
    if TYPE_CHECKING:
        if sys.version_info >= (3, 11) and sys.platform != 'never':
            @overload
            def __init__(self, value: int): ...
            @overload
            def __init__(self, value: str): ...
        else:
            @overload
            def __init__(self, password: str): ...
        def invisible(self): ...
class Registry:
    Item = Box
""",
        )
        self.assertEqual(set(symbols), {"Alias", "Direct"})
        for alias in symbols.values():
            self.assertEqual(alias["defined_in"], "aliasfixture._core")
            self.assertEqual(alias["original"], "Box")
            self.assertEqual(alias["constructor"], "TYPE_CHECKING")
            self.assertEqual(len(alias["overloads"]), 2)
        self.assertEqual(self.invoke(symbols["Alias"], value="7").value, 7)

    def test_public_alias_stub_describes_inherited_constructor(self):
        (self.package / "__init__.pyi").write_text(
            "from typing import TypeAlias\n"
            "Count: TypeAlias = int\n"
            "class Alias:\n    def __init__(self, x: Count): ...\n"
        )
        symbols = self.describe(
            "from ._core import Box\nAlias = Box\n__all__ = ['Alias']\n",
            "class Parent:\n    def __init__(self, x): self.x = x\n"
            "class Other: pass\nclass Box(Parent, Other): pass\n",
        )
        alias = symbols["Alias"]
        self.assertEqual(alias["defined_in"], "aliasfixture._core")
        self.assertEqual(alias["declaration_module"], "aliasfixture")
        self.assertEqual(alias["parameters"][0]["resolved"], "int")
        self.assertEqual(self.invoke(alias, x="42").x, 42)

    def test_alias_stub_cannot_replace_protected_or_incompatible_constructor(self):
        (self.package / "__init__.pyi").write_text(
            "class A:\n    def __init__(self, safe: int): ...\n"
            "class B:\n    def __init__(self, safe: int): ...\n"
        )
        symbols = self.describe(
            "class Private:\n    def __init__(self, password): pass\n"
            "class Normal:\n    def __init__(self, x): pass\n"
            "A = Private\nB = Normal\n"
        )
        self.assertTrue(symbols["A"]["requires_own_interface"])
        self.assertEqual(symbols["B"]["parameters"][0]["name"], "x")
        self.assertIn("ignored alias stub", str(self.data["diagnostics"]))

    def test_missing_runtime_evidence_remains_unavailable(self):
        (self.package / "_core.pyi").write_text("class OnlyStub: ...")
        symbols = self.describe("""
from typing import TYPE_CHECKING
from ._core import OnlyStub
if TYPE_CHECKING:
    class Ghost: pass
class Plain: pass
class Holder:
    if unknown:
        Attr = Plain
class Unresolved(Left, Right): pass
class Maybe:
    if unknown:
        def __init__(self, key): ...
A = OnlyStub
B = Ghost
C = Holder.Attr
D = factory()
E = Plain
if unknown:
    E = other
F = Unresolved
G = Maybe
raise AssertionError
""")
        for name in "ABCDE":
            self.assertEqual(symbols[name]["kind"], "constant")
        for name in "FG":
            self.assertTrue(symbols[name]["reason"])
            self.assertFalse(symbols[name]["signature"])

    def test_protected_constructors_never_gain_an_alias_form(self):
        symbols = self.describe("""
import hug
from typing import TYPE_CHECKING, overload
__all__ = ['A','B','C','D']
class Base:
    def __init__(self, password='hidden-canary'): ...
class Child(Base): pass
class Private:
    def __init__(self, *, _provider='hidden-canary'): ...
class Tagged:
    @hug.get()
    def __init__(self, value): ...
class Typed(Left, Right):
    if TYPE_CHECKING:
        @overload
        def __new__(cls, value: int): ...
        @overload
        def __new__(cls, token='hidden-canary'): ...
A = Child
B = Private
C = Tagged
D = Typed
""")
        self.assertNotIn("hidden-canary", str(self.data))
        for name in "ABCD":
            self.assertTrue(symbols[name]["requires_own_interface"])
            self.assertFalse(symbols[name]["parameters"])
            self.assertFalse(symbols[name]["overloads"])

    def test_holder_substitution_rejected_before_construction(self):
        alias = self.describe("""
class Box:
    def __init__(self, value: int): raise AssertionError
class Holder:
    Item = Box
Alias = Holder.Item
Holder.Item = object
""")["Alias"]
        with self.assertRaises(_installed_call._ReviewError):
            self.invoke(alias, value="1")

    def test_stale_overload_cannot_shift_value_into_hidden_parameter(self):
        alias = self.describe("""
from typing import TYPE_CHECKING, overload
class Parent:
    def __init__(self, _hidden=None, value=None): raise AssertionError
class Other: pass
class Box(Parent, Other):
    if TYPE_CHECKING:
        @overload
        def __init__(self, value: str): ...
        @overload
        def __init__(self, value: int): ...
Alias = Box
""")["Alias"]
        with self.assertRaisesRegex(_installed_call._ReviewError, "Private"):
            self.invoke(alias, value="1")

    def test_stale_public_positions_must_match_even_for_equal_values(self):
        def call(first=None, second=None, *rest): ...

        fields = [
            {
                "name": name,
                "kind": "POSITIONAL_OR_KEYWORD",
                "control": "text",
                "required": True,
            }
            for name in ("second", "first")
        ]
        with self.assertRaisesRegex(_installed_call._ReviewError, "order"):
            _installed_call._bind(call, fields, (["a", "a"], {}))
        rest = {
            "name": "rest",
            "kind": "VAR_POSITIONAL",
            "control": "json",
            "required": True,
        }
        with self.assertRaisesRegex(_installed_call._ReviewError, "order"):
            _installed_call._bind(call, [rest], ([1], {}))
        self.assertEqual(
            _installed_call._bind(
                call,
                [*reversed(fields), rest],
                (["a", "b", 1], {}),
            ),
            (["a", "b", 1], {}),
        )

    def test_review_covers_nonexported_dependency(self):
        alias = self.describe(
            """
from ._core import Box
__all__ = ['Alias']
Alias = Box
""",
            "class Box: pass",
        )["Alias"]
        (self.package / "_core.py").write_text("class Box: ...")
        with self.assertRaises(_installed_call._ReviewError):
            self.invoke(alias)
        self.assertNotIn("aliasfixture", sys.modules)

    def test_conditional_reexport_requires_matching_declarations_and_live_owner(self):
        fallback = self.package / "measure.py"
        fallback.write_text("def measure(text: str): return len(text)")
        source = """
__all__ = ['measure']
if bool(1):
    from ._core import measure
else:
    from .measure import measure
"""
        for parameter in ("password: str", "text: int", "text: str, *, extra=False"):
            with self.subTest(parameter=parameter):
                symbol = self.describe(source, f"def measure({parameter}): pass")[
                    "measure"
                ]
                self.assertEqual(symbol["kind"], "unknown")
        core = "def measure(text: str): return len(text) + 1"
        symbol = self.describe(source + "\nmeasure = str.upper", core)["measure"]
        with self.assertRaises(_installed_call._ReviewError):
            self.invoke(symbol, text="abc")
        sys.modules.pop("aliasfixture")
        symbol = self.describe(source, core)["measure"]
        self.assertEqual(
            _installed.resolve("aliasfixture.measure"), ("aliasfixture", "measure")
        )
        self.assertEqual(self.invoke(symbol, text="abc"), 4)

    def test_conditional_cache_and_revision(self):
        other = self.package / "other.py"
        other.write_text("def size(text: str): return len(text)")
        symbol = self.describe(
            """
from functools import lru_cache
__all__ = ['size']
if bool(1):
    from ._core import size as _fast
    size = lru_cache(maxsize=16)(_fast)
else:
    from .other import size
""",
            "def size(text: str): return len(text)",
        )["size"]
        self.assertEqual(self.invoke(symbol, text="abc"), 3)
        other.write_text("def size(password: str): return len(password)")
        with self.assertRaises(_installed_call._ReviewError):
            self.invoke(symbol, text="abc")

    def test_common_initializer_through_registry_aliases(self):
        parent = self.package / "base.py"
        parent.write_text("""
class Root:
    def __init__(self, size: int): self.size = size
class Left(Root): pass
class Right(Root): pass
class Registry:
    Item = Left
""")
        symbol = self.describe(
            """
from ._core import Container
__all__ = ['Box']
Box = Container.Item
""",
            """
from . import base
from .base import Right
class Item(base.Registry.Item, Right): pass
class Container:
    Item = Item
""",
        )["Box"]
        self.assertEqual(symbol["constructor"], "aliasfixture.base.Root")
        self.assertEqual(self.invoke(symbol, size="7").size, 7)
        parent.write_text(parent.read_text().replace("size: int", "password: str"))
        with self.assertRaises(_installed_call._ReviewError):
            self.invoke(symbol, size="7")
        reviewed = _installed.describe("aliasfixture")["symbols"][0]
        self.assertFalse(reviewed["signature"])
        self.assertNotIn("password", str(reviewed))

    def test_distinct_initializers_or_replaced_method(self):
        symbols = self.describe(
            """
from ._core import Left, Right
class Ambiguous(Left, Right): pass
class Changed(Left): pass
Changed.__init__ = Right.__init__
""",
            """
class Left:
    def __init__(self, value: str): pass
class Right:
    def __init__(self, value: str): raise AssertionError
""",
        )
        self.assertFalse(symbols["Ambiguous"]["signature"])
        with self.assertRaises(_installed_call._ReviewError):
            self.invoke(symbols["Changed"], value="hi")

    def test_inherited_methods_honor_overrides_and_protected_inputs(self):
        symbols = self.describe("""
__all__ = ['Box']
class _Base:
    def __init__(self, size: int): self.size = size
    def scaled(self, factor: int): return self.size * factor
    def login(self, password: str): pass
    def hidden(self): raise AssertionError
class Middle(_Base): pass
class Box(Middle):
    if bool(1):
        hidden = None
""")
        self.assertNotIn("Box.hidden", symbols)
        self.assertNotIn("_Base.scaled", symbols)
        self.assertTrue(symbols["Box.login"]["requires_own_interface"])
        self.assertNotIn("password", str(symbols["Box.login"]))
        self.assertEqual(symbols["Box.scaled"]["method_owner"], "_Base")
        form = _form("aliasfixture", symbols["Box.scaled"], symbols, external=True)
        self.assertEqual(
            _installed_call._invoke(
                "aliasfixture",
                self.data["origin"],
                dict(form, revision=self.data["revision"]),
                {"new.size": "6", "factor": "7"},
            ),
            42,
        )

    def test_replaced_inherited_method_is_denied(self):
        symbol = self.describe("""
class Parent:
    @staticmethod
    def label(text: str): return text
class Child(Parent): pass
Child.label = lambda text: None
""")["Child.label"]
        with self.assertRaises(_installed_call._ReviewError):
            self.invoke(symbol, text="hi")

    def test_direct_stub_does_not_erase_inherited_restrictions(self):
        (self.package / "__init__.pyi").write_text("""
class Child:
    def fetch(self, value: str) -> str: ...
""")
        symbol = self.describe("""
import hug
class Parent:
    @hug.get()
    def fetch(self, value): return value
class Child(Parent): pass
""")["Child.fetch"]
        self.assertTrue(symbol["requires_own_interface"])
        self.assertFalse(symbol["signature"])

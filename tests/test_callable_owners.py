"""Runtime signatures use the defining class without constructing a receiver."""

import importlib.util
import inspect
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._signatures import resolve, signature


class CallableOwners(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, HUG_STUB_PATH=""))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def load(self, source, stub):
        path = self.root / "local_shapes.py"
        path.write_text(source)
        path.with_suffix(".pyi").write_text(stub)
        spec = importlib.util.spec_from_file_location(path.stem, path)
        module = importlib.util.module_from_spec(spec)
        self.enterContext(patch.dict(sys.modules, {path.stem: module}))
        spec.loader.exec_module(module)
        return module

    def test_new_and_single_inheritance(self):
        module = self.load(
            """
class Base:
    def __new__(cls, count, *, label=""):
        raise AssertionError("never construct a receiver")
    def scale(self, factor): ...
class Derived(Base): pass
class Changed(Base):
    def __new__(cls, count, *, label=""): ...
""",
            """
class Base:
    def __new__(cls, count: int, *, label: str = ...) -> Base: ...
    def scale(self, factor: float) -> float: ...
class Derived(Base): ...
class Changed(Base): ...
""",
        )
        for cls in (module.Base, module.Derived):
            sig, info = resolve(cls)
            self.assertEqual(str(sig), "(count: int, *, label: str = '')")
            self.assertEqual(info["diagnostics"], [])
            self.assertIs(sig.return_annotation, inspect.Signature.empty)
        self.assertEqual(
            str(signature(module.Derived.scale)), "(self, factor: float) -> float"
        )
        self.assertEqual(signature(module.Changed), inspect.signature(module.Changed))

    def test_ambiguous_or_replaced_base_is_not_borrowed(self):
        module = self.load(
            """
class Base:
    def __init__(self, count): ...
class Other: pass
class Wrong(Base): pass
class Multiple(Base, Other): pass
class Right(Base): pass
""",
            """
class Base:
    def __init__(self, count: int) -> None: ...
class Other: ...
class Wrong(Other): ...
class Multiple(Base, Other): ...
class Right(Base): ...
""",
        )
        for cls in (module.Wrong, module.Multiple):
            self.assertEqual(signature(cls), inspect.signature(cls))
        self.assertIs(signature(module.Right).parameters["count"].annotation, int)

    def test_compiled_bound_and_unbound_methods(self):
        for method in (str.removeprefix, "example".removeprefix):
            sig, info = resolve(method)
            self.assertEqual(info["source"], "typeshed")
            self.assertIs(sig.parameters["prefix"].annotation, str)
            self.assertIs(sig.return_annotation, str)
            self.assertEqual("self" in sig.parameters, method is str.removeprefix)
            with self.assertRaises(TypeError):
                sig.bind(prefix="ex")

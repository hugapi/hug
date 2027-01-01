"""An unresolved export can point to a separate, explicit source selection."""

import runpy
import sys
import tempfile
import unittest
from importlib.machinery import EXTENSION_SUFFIXES
from pathlib import Path
from unittest.mock import patch

from hug._explorer import Explorer

from hug import _adapt, _installed


class ConditionalAdaptation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.package = root / "tilefixture"
        self.package.mkdir()
        self.enterContext(patch.object(_installed, "_roots", return_value=(root,)))
        self.enterContext(patch.dict("os.environ", HUG_STUB_PATH=""))
        self.enterContext(patch.object(sys, "path", [str(root), *sys.path]))
        self.enterContext(patch.dict(sys.modules))
        self.init = self.package / "__init__.py"
        self.init.write_text("""
if bool(1):
    from .plain import Tile, scale
else:
    try:
        from ._native import Tile, scale
    except ImportError:
        from .plain import Tile, scale
""")
        (self.package / ("_native" + EXTENSION_SUFFIXES[0])).touch()
        self.plain = self.package / "plain.py"
        self.plain.write_text("""
class Tile:
    def __init__(self, side: int, /, *, border: int = 1):
        self.width = side + 2 * border
    def area(self, side: int, /, *, new_side: int = 1) -> int:
        return self.width * side + new_side
def scale(value: int) -> int:
    return value * 2
""")

    def refusal(self, target):
        with self.assertRaises(ValueError) as error:
            _adapt._select("tilefixture." + target, construct="." in target)
        self.assertNotIn("tilefixture", sys.modules)
        self.assertNotIn("tilefixture.plain", sys.modules)
        return str(error.exception)

    def test_review_separate_implementation_before_constructing(self):
        (symbol,) = Explorer("tilefixture.Tile").catalog()["symbols"]
        self.assertEqual(symbol["kind"], "unknown")
        self.assertFalse(symbol["signature"])
        self.assertNotIn("conditional_origins", symbol)
        for name in ("Tile", "scale", "Tile.area"):
            command = f"hug adapt tilefixture.plain.{name}"
            if "." in name:
                command += " --construct"
            self.assertIn(command + " --preview", self.refusal(name))
        module, form = _adapt._select("tilefixture.plain.Tile.area", construct=True)
        source = _adapt._render(module, form)
        self.assertIn("from tilefixture.plain import Tile", source)
        self.assertNotIn("tilefixture", sys.modules)
        wrapper = self.package.parent / "area.py"
        wrapper.write_text(source)
        namespace = runpy.run_path(str(wrapper))
        self.assertEqual(namespace["area"](3, new_new_border=2, side=5, new_side=7), 42)

    def test_no_command_for_unsupported_or_hidden_declarations(self):
        for source in (
            "__all__ = []\nclass Tile: pass",
            "class Tile:\n    def __init__(self, password: str): pass",
            "from .other import Tile",
            "class Tile:\n    def __init__(self): pass\n    def area(self, password: str): pass",
            "class Tile:\n    def __init__(self): pass\n    @property\n    def area(self): pass",
            "class Tile:\n    def __init__(self): pass",
            "invalid !",
        ):
            with self.subTest(source=source):
                self.plain.write_text(source)
                self.assertNotIn("hug adapt", self.refusal("Tile.area"))
        self.plain.unlink()
        self.assertNotIn("hug adapt", self.refusal("Tile"))

    def test_export_restrictions_and_private_paths(self):
        self.init.write_text("__all__ = ['scale']\n" + self.init.read_text())
        self.assertNotIn("hug adapt", self.refusal("Tile"))
        self.init.write_text(self.init.read_text().replace(".plain", "._plain"))
        self.plain.rename(self.package / "_plain.py")
        self.assertNotIn("hug adapt", self.refusal("scale"))

    def test_do_not_suggest_stub_only_reexports_or_guarded_classes(self):
        source = self.plain.read_text()
        (self.package / "other.py").write_text(source)
        for declarations in (
            "__all__ = ['scale']\n" + source,
            "from .other import Tile",
            "import hug\n@hug.cli\n" + source.lstrip(),
            source.replace("side: int, /, *, border", "password: int, /, *, border"),
        ):
            with self.subTest(declarations=declarations):
                self.plain.write_text(declarations)
                for target in ("Tile", "Tile.area"):
                    self.assertNotIn("hug adapt", self.refusal(target))
        self.plain.write_text("")
        self.plain.with_suffix(".pyi").write_text(source)
        self.assertNotIn("hug adapt", self.refusal("Tile.area"))

    def test_no_implicit_implementation_for_trusted_calls(self):
        explorer = Explorer("tilefixture.Tile")
        data = explorer.catalog()
        for trust in (False, True):
            response = explorer.request(
                {
                    "action": "run",
                    "module": data["module"],
                    "symbol": "Tile",
                    "values": {},
                    "trust": trust,
                }
            )
            self.assertIn("error", response)
            self.assertNotIn("tilefixture", sys.modules)

    def test_optional_gap_before_varargs_requires_an_explicit_choice(self):
        self.init.write_text("")
        self.plain.write_text("""
def scale(value: int, transform=None, *args, factor: int, **kwargs) -> int:
    assert transform is None and not args and not kwargs
    return value * factor
""")
        module, form = _adapt._select("tilefixture.plain.scale")
        with self.assertRaisesRegex(ValueError, "--required-only --preview"):
            _adapt._render(module, form)
        source = _adapt._render(module, form, required_only=True)
        self.assertNotIn("tilefixture", sys.modules)
        wrapper = self.package.parent / "scale.py"
        wrapper.write_text(source)
        scale = runpy.run_path(str(wrapper))["scale"]
        self.assertEqual(scale(6, factor=7), 42)
        with self.assertRaises(TypeError):
            scale(6, 2, factor=7)

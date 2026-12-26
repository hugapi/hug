"""A reviewed alias must still designate the same public Python object."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug._library import resolve


class LocalAlias(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(sys, "path", [str(self.root), *sys.path]))
        for module in ("alias_rates", "alias_proxy"):
            self.addCleanup(sys.modules.pop, module, None)
        self.rates = self.root / "alias_rates.py"
        self.rates.write_text("""
from pathlib import Path

def calculate_rate(distance: int):
    Path(__file__).with_name("called").touch()
    return distance * 2

delivery = calculate_rate
__all__ = ["delivery"]
""")
        self.called = self.root / "called"

    def selected(self, target="alias_rates.delivery"):
        return resolve(self.root, target, types={}, origin="alias_rates.calculate_rate")

    def test_local_alias_can_be_the_only_export(self):
        delivery = self.selected()
        self.assertEqual(delivery.__name__, "delivery")
        with self.assertRaises(ValueError):
            self.selected("alias_rates.calculate_rate")
        self.assertFalse(self.called.exists())
        self.assertEqual(delivery(12), 24)
        self.assertTrue(self.called.exists())

    def test_export_and_original_binding_are_both_checked_at_selection(self):
        self.selected()
        module = sys.modules["alias_rates"]
        with (
            patch.object(module, "__all__", ["calculate_rate"]),
            self.assertRaises(ValueError),
        ):
            self.selected()
        with (
            patch.object(module, "calculate_rate", None),
            self.assertRaises(ValueError),
        ):
            self.selected()
        self.assertFalse(self.called.exists())

    def test_reexport_cannot_reveal_an_excluded_definition(self):
        (self.root / "alias_proxy.py").write_text(
            "from alias_rates import calculate_rate as delivery\n"
        )
        with self.assertRaises(ValueError):
            self.selected("alias_proxy.delivery")
        self.assertFalse(self.called.exists())

    def test_registered_alias_requires_the_authored_interface(self):
        with self.rates.open("a") as stream:
            stream.write('import hug\nhug.get("/price")(delivery)\n')
        with self.assertRaisesRegex(ValueError, "registered"):
            self.selected()
        self.assertFalse(self.called.exists())

"""Static discovery tests for the installed SDK."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hug import _stdlib


def symbols(module):
    return {s["name"]: s for s in _stdlib.describe(module)["symbols"]}


class CatalogTests(unittest.TestCase):
    def test_interpreter_and_hierarchy(self):
        rows = _stdlib.inventory()
        names = {row["name"] for row in rows}
        self.assertEqual({n for n in names if "." not in n}, sys.stdlib_module_names)
        self.assertEqual(sorted(names), [row["name"] for row in rows])
        self.assertIn("email.mime.text", names)
        self.assertNotIn("site-packages", names)
        for row in rows:
            if not row["available"]:
                self.assertTrue(_stdlib.describe(row["name"])["reason"])
        self.assertEqual(_stdlib.describe("sys")["kind"], "builtin")
        self.assertIn(_stdlib.describe("math")["kind"], {"builtin", "extension"})
        rows[0]["name"] = "changed"
        self.assertNotIn("changed", [r["name"] for r in _stdlib.inventory()])

    def test_only_catalogued_modules(self):
        for name in ("../math", "json.__init__", "not_a_stdlib_name", "email.unknown"):
            with self.assertRaises(ValueError):
                _stdlib.describe(name)

    def test_stub_declarations_and_source_docs(self):
        sqrt = symbols("math")["sqrt"]
        self.assertEqual(sqrt["source"], "typeshed")
        self.assertEqual(sqrt["parameters"][0]["kind"], "POSITIONAL_ONLY")
        self.assertEqual(sqrt["returns"], "float")
        self.assertEqual(symbols("math")["pi"]["kind"], "constant")
        self.assertTrue(symbols("calendar")["isleap"]["doc"])
        date = symbols("datetime")
        self.assertEqual(
            [p["name"] for p in date["date"]["parameters"]], ["year", "month", "day"]
        )
        self.assertEqual(date["date.isoformat"]["parameters"], [])
        self.assertEqual(date["date.today"]["kind"], "classmethod")
        combo = symbols("itertools")["combinations"]
        self.assertGreater(len(combo["overloads"]), 1)
        self.assertEqual(combo["parameters"][1]["annotation"], "int")
        json.dumps(combo)

    def test_no_execution_even_for_defaults_or_class_bodies(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.py"
            marker = Path(directory) / "called"
            path.write_text(f"""
from pathlib import Path
__all__ = ["Example", "alias"]
def hidden(): pass
class Example:
    Path({str(marker)!r}).touch()
    def __init__(self, a, /, b=object(), *, c: str): pass
    @staticmethod
    def echo(value): pass
    @property
    def value(self): pass
    async def wait(self): pass
""")
            entry = _stdlib._entry("sample", "source", path)
            with patch.dict(_stdlib._catalog(), sample=entry):
                rows = symbols("sample")
                self.assertFalse(marker.exists())
                self.assertNotIn("hidden", rows)
                self.assertEqual(
                    rows["Example"]["signature"],
                    "(a, /, b=object(), *, c: str) -> Example",
                )
                self.assertEqual(rows["Example.echo"]["parameters"][0]["name"], "value")
                for name in ("Example.value", "Example.wait", "alias"):
                    self.assertTrue(rows[name]["reason"])
                path.write_text("def (")
                broken = _stdlib.describe("sample")
                self.assertTrue(broken["diagnostics"])
                self.assertTrue(broken["reason"])

    def test_one_level_relative_and_star_reexports(self):
        future = symbols("concurrent.futures")["Future.result"]
        self.assertEqual(future["defined_in"], "concurrent.futures._base")
        self.assertEqual(future["kind"], "method")
        self.assertEqual(
            symbols("collections.abc")["Mapping"]["defined_in"], "_collections_abc"
        )

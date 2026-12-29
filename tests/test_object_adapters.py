"""Private projections and statically proposed adaptations have separate boundaries."""

import json
import runpy
import tempfile
import unittest
from dataclasses import dataclass, field
from decimal import Decimal
from importlib.util import find_spec
from pathlib import Path

from hug._adapt import _render
from hug._explorer import Explorer
from hug._explorer_call import _present
from hug._local_result import local_result
from hug._presentation_objects import present


def inventory():
    from pandas import DataFrame

    return DataFrame({"lot": ["lot-7"], "count": [2]}).set_index("lot")


class ResultAdapters(unittest.TestCase):
    def saved(self, source):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(folder, "reviewed.py")
        path.write_text(source, encoding="utf-8")
        return runpy.run_path(str(path))

    def test_private_fields_and_exact_decimal(self):
        @dataclass(slots=True)
        class Parcel:
            destination: str
            details: str = field(repr=False)

        view = present(Parcel("Lima", "private"))
        self.assertEqual(view["rows"], [["destination", "Lima"]])
        self.assertNotIn("private", json.dumps(view))
        self.assertEqual(present(Decimal("0.100"))["text"], "0.100")
        self.assertFalse(Explorer().local_results)

    @unittest.skipUnless(find_spec("PIL"), "requires Pillow")
    def test_local_image_never_changes_public_projection(self):
        from PIL import Image

        value = Image.new("RGB", (2, 3), "blue")
        before = _present(value)
        result = local_result(value)
        self.assertIn("png", result["preview"])
        self.assertEqual(result["result"], ["RGB", [2, 3], [0, 0, 255]])
        self.assertEqual(_present(value), before)
        self.assertTrue(before["truncated"])
        self.assertNotIn("preview", before)

    @unittest.skipUnless(find_spec("pandas"), "requires pandas")
    def test_private_columns_are_not_automatic_exports(self):
        from pandas import DataFrame

        value = DataFrame([{"label": "Visible", "authorization": "hidden"}])
        self.assertNotIn("hidden", json.dumps(present(value)))
        self.assertTrue(local_result(value)["truncated"])
        self.assertTrue(_present(value)["truncated"])
        for series in (value["authorization"], value.iloc[0]):
            self.assertNotIn("hidden", str(present(series).get("rows")))
            self.assertTrue(local_result(series)["truncated"])
            self.assertIsNone(local_result(series)["result"])

    @unittest.skipUnless(find_spec("PIL"), "requires Pillow")
    def test_reviewed_image_wrapper_preserves_omitted_fill(self):
        from hug._adapt import _select

        source = _render(*_select("PIL.Image.new", construct=False))
        scope = self.saved(source)
        self.assertEqual(
            scope["new"]("RGB", "[1,2]", "blue"), ("RGB", (1, 2), (0, 0, 255))
        )
        self.assertEqual(scope["new"]("L", "[2,2]"), ("L", (2, 2), 0))
        self.assertEqual(scope["new"]("L", "[0,2]"), ("L", (0, 2), None))
        self.assertNotIn("as int", source)

    @unittest.skipUnless(find_spec("pandas"), "requires pandas")
    def test_explicit_records_projection(self):
        from hug._adapt import _select

        source = _render(
            *_select("pandas.DataFrame", construct=False),
            json_inputs=["data"],
            result="records",
        )
        scope = self.saved(source)
        self.assertEqual(scope["DataFrame"](data='{"n":[2,3]}'), [{"n": 2}, {"n": 3}])

    @unittest.skipUnless(find_spec("pandas"), "requires pandas")
    def test_table_choices_omit_named_index_until_explicit_python_edit(self):
        form = {
            "name": "inventory",
            "returns": "DataFrame",
            "kind": "function",
            "reason": "",
            "signature": "() -> DataFrame",
            "parameters": [],
            "overloads": 0,
            "doc": "",
        }
        for choice, expected, with_index in [
            ("records", [{"count": 2}], [{"lot": "lot-7", "count": 2}]),
            ("columns", {"count": [2]}, {"lot": ["lot-7"], "count": [2]}),
        ]:
            with self.subTest(choice=choice):
                source = _render(__name__, form, result=choice)
                self.assertIn("omit the DataFrame index", source)
                self.assertIn(".reset_index()", source)
                self.assertEqual(self.saved(source)["inventory"](), expected)
                edited = source.replace(
                    "_result.to_dict", "_result.reset_index().to_dict"
                )
                self.assertEqual(self.saved(edited)["inventory"](), with_index)
        raw = self.saved(_render(__name__, form, result="raw"))["inventory"]()
        self.assertEqual(raw.index.name, "lot")
        self.assertEqual(raw.index.tolist(), ["lot-7"])

    @unittest.skipUnless(find_spec("numpy"), "requires numpy")
    def test_numeric_scalars_keep_value_without_custom_display_hooks(self):
        import numpy as np

        class Custom(np.int64):
            def __str__(self):
                raise AssertionError

        self.assertEqual(present(np.int64(5)), {"kind": "number", "text": "5"})
        self.assertEqual(present(np.float32(2.25))["text"], "2.25")
        self.assertEqual(present(np.bool_(True))["kind"], "boolean")
        self.assertEqual(present(Custom(3))["kind"], "opaque")
        if find_spec("pandas"):
            import pandas as pd

            totals = pd.DataFrame({"units": [2, 3]}).sum()
            self.assertEqual(present(totals)["rows"], [["units", "5"]])

    def test_defaults_are_scoped_and_overridable(self):
        form = {
            "name": "parse",
            "returns": "Version",
            "kind": "function",
            "reason": "",
            "signature": "() -> Version",
            "parameters": [],
            "overloads": 0,
            "doc": "",
        }
        source = _render("packaging.version", form)
        self.assertIn("--result raw", source)
        self.assertIn("return _text(_result)", source)
        self.assertIn(
            "return _result", _render("packaging.version", form, result="raw")
        )
        self.assertIn("return _call()", _render("unrelated", form))
        self.assertIn(
            "return _result.major", _render("packaging.version", form, field="major")
        )

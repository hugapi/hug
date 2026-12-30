"""Result transport checks against the installed worker."""

import array
import datetime
import decimal
import importlib.util
import json
import unittest
from collections import namedtuple
from dataclasses import dataclass, field
from typing import ClassVar

from hug._explorer_call import _present


class ResultTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("pint"), "needs pint")
    def test_registry_quantity_only_projects_a_simple_numeric_unit(self):
        import pint

        quantity = pint.UnitRegistry().Quantity

        class Private(quantity):
            def __str__(self):
                raise AssertionError("must not format subclasses")

        class Hidden:
            def __format__(self, spec):
                raise AssertionError("must not format arbitrary magnitudes")

        hidden = quantity("2 meter")
        hidden._magnitude = Hidden()
        exact = pint.Quantity(2, "meter")
        exact._magnitude = Hidden()
        for value in (
            Private(2, "meter"),
            hidden,
            exact,
            pint.Quantity(2, "meter/second"),
            pint.Quantity(list(range(5000)), "meter"),
            pint.Quantity("2 dimensionless"),
            quantity("2 meter/second"),
            quantity([1, 2], "meter"),
        ):
            reply = _present(value)
            self.assertTrue(reply["truncated"])
            self.assertNotIn("meter", reply["display"])
        for value in (quantity("2 meter"), pint.Quantity(2, "meter")):
            self.assertEqual(
                _present(value),
                {"result": "2 meter", "display": "2 meter", "truncated": False},
            )

    def test_scalar_text_and_reply_contract(self):
        for value, text in [
            (None, "None"),
            (False, "False"),
            (decimal.Decimal("1.30"), "1.30"),
            (datetime.date(2024, 2, 29), "2024-02-29"),
            (float("inf"), "inf"),
        ]:
            reply = _present(value)
            self.assertEqual(set(reply), {"display", "result", "truncated"})
            self.assertEqual(reply["display"], text)
            self.assertFalse(reply["truncated"])
            json.dumps(reply, allow_nan=False)

    def test_bytes_keep_identity_and_bound_both_views(self):
        for value in (b"hello", bytearray(b"hello")):
            reply = _present(value)
            self.assertEqual(reply["result"], str(value))
            self.assertEqual(reply["display"], str(value))
            self.assertEqual(
                reply["bytes"], {"length": 5, "hex": "68656c6c6f", "utf8": "hello"}
            )
            self.assertFalse(reply["truncated"])
        reply = _present(b"a" * 1023 + "é".encode())
        self.assertTrue(reply["truncated"])
        self.assertNotIn("utf8", reply["bytes"])
        self.assertEqual(len(reply["bytes"]["hex"]), 2048)
        self.assertNotIn("a" * 1025, _present([b"a" * 100000])["display"])

    def test_noncontiguous_and_scalar_buffers(self):
        values = memoryview(array.array("i", [2, 4, 6]))
        self.assertEqual(_present(values[::-2])["result"], [6, 2])
        scalar = memoryview(b"\x05").cast("B", shape=[])
        self.assertEqual(_present(scalar)["result"], 5)
        self.assertEqual(
            _present(memoryview(b"\x00\x01").cast("?"))["result"], [False, True]
        )
        large = _present(array.array("d", [0]) * 100000)
        self.assertTrue(large["truncated"])
        self.assertIn("100000", large["display"])

    def test_iteration_looks_ahead_once_and_propagates_failure(self):
        calls = []

        def rows():
            for index in range(100):
                calls.append(index)
                yield {"index": index}

        reply = _present(rows())
        self.assertTrue(reply["truncated"])
        self.assertEqual(reply["result"][-1], {"index": 49})
        self.assertTrue(reply["iterator_preview"])
        self.assertEqual(len(calls), 51)
        self.assertFalse(_present(iter(range(50)))["truncated"])
        with self.assertRaises(ZeroDivisionError):
            _present(1 / n for n in (1, 0))

    def test_only_a_cut_short_top_level_iterator_offers_a_restart(self):
        for value in (
            list(range(51)),
            iter(range(50)),
            [iter(range(51))],
            iter(["x" * 5000]),
        ):
            with self.subTest(value=value):
                self.assertNotIn("iterator_preview", _present(value))
        reply = _present(iter([{1: "value"}] * 51))
        self.assertTrue(reply["iterator_preview"])
        self.assertIn("dictionary keys", reply["guidance"])
        self.assertNotIn("token", reply)

    def test_aggregate_limits_and_cycles(self):
        recursive = []
        recursive.append(recursive)
        for obj in [recursive, 1 << 100000, ["x" * 100000] * 50, [[1] * 50] * 50]:
            reply = _present(obj)
            self.assertTrue(reply["truncated"])
            self.assertLess(len(json.dumps(reply)), 40000)

    def test_declared_data_only(self):
        @dataclass(slots=True)
        class Line:
            count: int
            note: str = field(repr=False)
            shared: ClassVar[str] = "CANARY"

        @dataclass
        class Order:
            lines: list
            access_token: str
            _internal: int

            @property
            def total(self):
                raise AssertionError

        order = Order([Line(2, "CANARY")], "CANARY", 7)
        order.extra = "CANARY"
        reply = _present(order)
        self.assertEqual(reply["result"], {"lines": [{"count": 2}]})
        self.assertNotIn("CANARY", json.dumps(reply))
        self.assertTrue(reply["truncated"])

    def test_no_conversion_or_discovery_hooks(self):
        class Opaque:
            def fail(self, *args):
                raise AssertionError

            __getattribute__ = __str__ = __repr__ = __buffer__ = __iter__ = fail
            __dict__ = __next__ = property(fail)
            model_dump = tolist = fail

        obj = Opaque()
        reply = _present({obj: "CANARY", "row": obj})
        self.assertEqual(reply["result"], {"row": "<Opaque>"})
        self.assertTrue(reply["truncated"])

    def test_sensitive_keys_and_named_tuples(self):
        point = namedtuple("Point", "x y")
        login = namedtuple("Login", "user password")
        self.assertEqual(_present(point(2, 3))["result"], [2, 3])
        reply = _present(
            {
                "AUTHORIZATION": "CANARY",
                "a": {"apiKey": "CANARY"},
                "b": login("user", "CANARY"),
                "_private": "CANARY",
            }
        )
        self.assertNotIn("CANARY", json.dumps(reply))
        self.assertTrue(reply["truncated"])

    def test_optional_numpy_buffers(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("optional NumPy")
        for obj, expected in [
            (np.int64(5), 5),
            (np.float32(1.5), 1.5),
            (np.bool_(True), True),
            (np.arange(4).reshape(2, 2), [[0, 1], [2, 3]]),
        ]:
            reply = _present(obj)
            self.assertEqual(reply["result"], expected)
            self.assertIs(type(reply["result"]), type(expected))
            self.assertFalse(reply["truncated"])
        self.assertTrue(_present(np.empty((256, 256, 256, 0)))["truncated"])
        self.assertNotIn(
            "CANARY", _present(np.array(["CANARY"], dtype=object))["display"]
        )

    def test_optional_model_fields(self):
        try:
            from pydantic import BaseModel, Field, computed_field
        except ImportError:
            self.skipTest("optional Pydantic v2")

        class Entry(BaseModel):
            count: int
            hidden: str = Field(repr=False)
            omitted: str = Field(exclude=True)
            alias: str = Field(serialization_alias="password")

            @computed_field
            @property
            def calculated(self) -> str:
                raise AssertionError

            def model_dump(self, *args, **kwargs):
                raise AssertionError

        reply = _present(
            Entry(count=3, hidden="CANARY", omitted="CANARY", alias="CANARY")
        )
        self.assertEqual(reply["result"], {"count": 3})
        self.assertTrue(reply["truncated"])

    def test_hidden_records_and_field_descriptors(self):
        @dataclass(repr=False)
        class Hidden:
            name: str

        @dataclass
        class Entry:
            label: str

        entry = Entry("CANARY")

        def fail(self):
            raise AssertionError

        Entry.label = property(fail)

        class Masked(str):
            __str__ = fail

        for obj in (entry, Hidden("CANARY"), Masked("CANARY")):
            reply = _present(obj)
            self.assertTrue(reply["truncated"])
            self.assertNotIn("CANARY", json.dumps(reply))

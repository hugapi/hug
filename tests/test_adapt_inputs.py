"""Exercise the saved Python without relying on Explorer's worker."""

import runpy
import tempfile
import unittest
from decimal import InvalidOperation, localcontext
from pathlib import Path
from unittest.mock import patch

from hug import _adapt


class AdaptInputs(unittest.TestCase):
    def wrapper(self, target, *, construct=False, **options):
        module, form = _adapt._select(target, construct=construct)
        source = _adapt._render(module, form, **options)
        self.assertNotIn("import hug", source)
        self.assertNotIn("from hug", source)
        self.assertNotIn("_stdlib_inputs", source)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "wrapper.py"
            path.write_text(source, encoding="utf-8")
            namespace = runpy.run_path(str(path))
        return namespace[form["name"].split(".")[-1]]

    def test_named_json_input_and_bounded_items(self):
        first = self.wrapper(
            "builtins.reversed", json_inputs=["sequence"], result="items"
        )
        self.assertEqual(first("[1,2]"), [2, 1])
        with self.assertRaises(ValueError):
            first("bad JSON")
        for keys in (["missing"], ["sequence", "sequence"], ["__dict__"]):
            with self.assertRaises(ValueError):
                self.wrapper("builtins.reversed", json_inputs=keys)
        with self.assertRaises(ValueError):
            self.wrapper("decimal.Context.add", construct=True, json_inputs=["x"])
        self.assertEqual(len(self.wrapper("itertools.count", result="items")()), 100)

    def test_required_only_leaves_defaults_in_the_library(self):
        add = self.wrapper("decimal.Context.add", construct=True, required_only=True)
        self.assertEqual(add("1.0", "2.0"), "3.0")
        with self.assertRaises(TypeError):
            add("1", "2", new_prec=3)

    def test_explicit_byte_conversion_for_unannotated_result(self):
        self.assertEqual(
            self.wrapper("builtins.bytes.fromhex", byte_format="ascii")("41"), "A"
        )

    def test_decimal_operands_and_optional_modulo(self):
        add = self.wrapper("decimal.Context.add", construct=True)
        self.assertEqual(
            add(x="1.00000000000000000001", y="2"), "3.00000000000000000001"
        )
        with localcontext() as context:
            context.traps[InvalidOperation] = False
            with self.assertRaisesRegex(ValueError, "decimal"):
                add(x="bad", y="2")
        power = self.wrapper("decimal.Context.power", construct=True)
        self.assertEqual(power(a="2", b="3"), "8")
        self.assertEqual(power(a="2", b="3", modulo="5"), "3")

    def test_decimal_context_on_receiver_and_method(self):
        quantize = self.wrapper("decimal.Decimal.quantize", construct=True)
        self.assertEqual(
            quantize(
                new_value="1.225",
                new_context='{"prec": 10}',
                exp="0.01",
                context='{"prec": 6, "rounding": "ROUND_HALF_UP"}',
            ),
            "1.23",
        )
        for bad in (
            '{"prec": true}',
            '{"prec": 1001}',
            '{"prec": 3, "traps": []}',
            '{"prec": 3, "rounding": "unknown"}',
            "broken",
        ):
            for key in ("new_context", "context"):
                with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                    quantize(exp="1", **{key: bad})

    def test_fraction_text_default_ratios_and_limits(self):
        fraction = self.wrapper("fractions.Fraction", result="text")
        self.assertEqual(fraction(), "0")
        self.assertEqual(fraction("3/4", "2"), "3/8")
        self.assertEqual(fraction("0.1"), "1/10")
        for bad in ("1/0", "NaN", "1e1001", "1" * 1001):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                fraction(bad)
        convert = self.wrapper("fractions.Fraction.from_decimal", result="text")
        self.assertEqual(convert("0.125"), "1/8")
        with self.assertRaises(ValueError):
            convert("1e-1001")

    def test_iso_fields_and_fixed_offsets(self):
        combine = self.wrapper("datetime.datetime.combine")
        self.assertEqual(
            combine("2024-02-29", "12:00+05:30").isoformat(),
            "2024-02-29T12:00:00+05:30",
        )
        with self.assertRaises(ValueError):
            combine("2023-02-29", "12:00")
        time = self.wrapper("datetime.time")
        self.assertEqual(time(tzinfo="-00:30"), "00:00:00-00:30")
        self.assertEqual(time(tzinfo="null"), time())
        with self.assertRaises(ValueError):
            time(tzinfo="+24:00")
        offset = self.wrapper("datetime.timezone.utcoffset", construct=True)
        self.assertEqual(offset("Z", dt="null").total_seconds(), 0)
        self.assertEqual(offset("+05:30", dt="2024-02-29T12:00").total_seconds(), 19800)
        with self.assertRaises(ValueError):
            offset("UTC", dt="now")

    def test_distribution_requires_finite_numbers_and_positive_sigma(self):
        overlap = self.wrapper("statistics.NormalDist.overlap", construct=True)
        self.assertEqual(overlap(other='{"mu": 0, "sigma": 1}'), 1.0)
        for bad in (
            '{"mu": 0, "sigma": 0}',
            '{"mu": false, "sigma": 1}',
            '{"mu": 1e9999, "sigma": 1}',
            '{"mu": 0, "sigma": 1, "extra": 1}',
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                overlap(other=bad)

    def test_missing_converter_source_refuses_generation(self):
        with (
            patch.object(_adapt.inspect, "getsource", side_effect=OSError),
            self.assertRaisesRegex(ValueError, "Write a Python wrapper"),
        ):
            self.wrapper("datetime.time")

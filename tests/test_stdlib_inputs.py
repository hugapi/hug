"""Reviewed input formats are independent of annotations and call eligibility."""

import unittest
from datetime import time, timedelta, timezone
from decimal import Decimal
from fractions import Fraction

from hug._stdlib_inputs import adapt_field, convert_input


class StandardInputs(unittest.TestCase):
    def test_no_inference_from_annotations_or_similar_names(self):
        field = {"name": "other", "resolved": "Decimal", "control": "auto"}
        for module, operation in (
            ("sample", "Decimal.compare"),
            ("decimal", "Other.compare"),
            ("decimal", "Decimal.unreviewed"),
        ):
            self.assertIs(adapt_field(module, operation, field), field)
            self.assertEqual(convert_input(module, operation, "other", "1"), "1")
        self.assertEqual(
            adapt_field("decimal", "Decimal.compare", field)["control"], "text"
        )
        self.assertEqual(field["control"], "auto")

    def test_exact_inputs(self):
        self.assertEqual(
            convert_input("decimal", "Context.fma", "z", "1.00000000000000000001"),
            Decimal("1.00000000000000000001"),
        )
        self.assertEqual(
            convert_input(
                "fractions", "Fraction.limit_denominator", "new.numerator", "0.1"
            ),
            Fraction(1, 10),
        )
        self.assertEqual(
            convert_input("datetime", "time.isoformat", "new.tzinfo", "-00:30"),
            timezone(timedelta(minutes=-30)),
        )
        self.assertIsNone(
            convert_input("datetime", "datetime.replace", "tzinfo", "null")
        )
        self.assertTrue(convert_input("decimal", "Context.is_nan", "x", "NaN").is_nan())

    def test_end_of_day_follows_interpreter_iso_time(self):
        try:
            expected = time.fromisoformat("24:00")
        except ValueError:
            with self.assertRaises(ValueError):
                convert_input("datetime", "datetime.combine", "time", "24:00")
        else:
            self.assertEqual(
                convert_input("datetime", "datetime.combine", "time", "24:00"), expected
            )

    def test_bad_data(self):
        for module, operation, key, values in (
            (
                "decimal",
                "Decimal.sqrt",
                "context",
                [
                    [],
                    {"prec": True},
                    {"prec": 1001},
                    {"prec": 3, "traps": []},
                    {"prec": 2, "rounding": "unknown"},
                ],
            ),
            ("decimal", "Context.add", "x", ["Decimal('1')", 0.1, True, {}]),
            ("fractions", "Fraction", "numerator", ["1/0", "1e9999999", "NaN"]),
            ("fractions", "Fraction.from_decimal", "dec", ["1e-9999999", "Infinity"]),
            ("datetime", "datetime.combine", "date", ["2023-02-29", "today"]),
            ("datetime", "datetime.combine", "time", ["24:01", "now()"]),
            (
                "datetime",
                "timezone",
                "offset",
                ["+24:00", "-00:60", "local", "Europe/Paris"],
            ),
            (
                "statistics",
                "NormalDist.overlap",
                "other",
                [
                    {"mu": 1, "sigma": False},
                    {"mu": 1, "sigma": 0},
                    {"mu": float("nan"), "sigma": 1},
                    {"mu": 0, "sigma": 1, "seed": 1},
                    [],
                ],
            ),
        ):
            for value in values:
                with (
                    self.subTest(operation=operation, value=value),
                    self.assertRaises(ValueError),
                ):
                    convert_input(module, operation, key, value)

"""Numeric workflow returns are explicit, scalar and ordinary Python."""

import contextlib
import importlib.util
import runpy
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from hug._workspace import Workspace


class WorkflowNumbers(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            contextlib.chdir(self.enterContext(tempfile.TemporaryDirectory()))
        )
        self.workspace = Workspace()
        self.addCleanup(self.workspace.close)
        self.request(
            "call",
            module="operator",
            name="getitem",
            args=[[5], 0],
            label="answer",
            approval="once",
        )
        self.options = self.request("function_options")["options"]

    def request(self, op, **fields):
        reply = self.workspace.request(dict(op=op, **fields))
        self.assertTrue(reply["ok"], reply)
        return reply

    def export(self, projection):
        self.assertIn(projection, self.options["projections"])
        plan = {
            "revision": self.options["revision"],
            "name": "measure",
            "result": "answer",
            "projection": projection,
            # A public input may shadow the built-in conversion.
            "parameters": {"1": "float"},
        }
        preview = self.request("function_preview", **plan)
        filename = f"measure_{projection}.py"
        self.request(
            "save_function", filename=filename, digest=preview["digest"], **plan
        )
        self.assertEqual(Path(filename).read_text(), preview["source"])
        return runpy.run_path(filename)["measure"]

    def test_float_is_finite_and_explicit(self):
        measure = self.export("float")
        self.assertIs(measure.__annotations__["return"], float)
        self.assertIs(type(measure()), float)
        self.assertEqual(measure(Fraction(1, 3)), 1 / 3)
        for value in (float("nan"), float("inf"), -float("inf")):
            with self.assertRaisesRegex(ValueError, "finite"):
                measure(value)
        with self.assertRaises(OverflowError):
            measure(10**400)

    def test_integer_uses_exact_index_without_int_or_truth_testing(self):
        class Count(int):
            def __int__(self):
                raise AssertionError

            def __bool__(self):
                raise AssertionError

        measure = self.export("integer")
        self.assertIs(measure.__annotations__["return"], int)
        for value in (0, -3, 2**70 + 1):
            result = measure(Count(value))
            self.assertIs(type(result), int)
            self.assertEqual(result, value)
        for value in (5.0, -1.5, Fraction(7, 2)):
            with self.assertRaises(TypeError):
                measure(value)

    def test_no_parsing_truth_or_complex_conversion(self):
        for projection in ("integer", "float"):
            measure = self.export(projection)
            for value in (True, False, "5", b"5", None, [5], 5 + 0j, 5 + 2j):
                with (
                    self.subTest(projection=projection, value=value),
                    self.assertRaises(TypeError),
                ):
                    measure(value)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "needs NumPy")
    def test_scientific_scalars_and_unchanged_raw(self):
        import numpy as np

        raw = self.export("raw")
        number = self.export("float")
        count = self.export("integer")
        mean = np.mean([4, 6])
        self.assertIs(raw(mean), mean)
        self.assertIs(type(number(mean)), float)
        self.assertEqual(number(np.mean([4, 10])), 7.0)
        total = np.sum([4, 10])
        self.assertIs(type(count(total)), int)
        self.assertEqual(count(total), 14)
        for value in (np.bool_(True), np.complex128(3 + 2j), np.array([5])):
            for measure in (number, count):
                with self.assertRaises(TypeError):
                    measure(value)

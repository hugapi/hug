import subprocess
import sys
import unittest
from importlib.util import find_spec

from hug._objects import ObjectSession, Ref


class ObjectTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("PIL"), "requires Pillow")
    def test_pillow(self):
        s = ObjectSession()
        image = s.call(
            "PIL.Image",
            "new",
            ["RGB", [40, 20], "blue"],
            {},
            approval="once",
            label="image",
        )
        self.assertIn("resize", s.members(image))
        small = s.invoke(image, "resize", [[10, 5]], {}, approval="once", label="small")
        original = s.value(image)
        mutation = s.invoke(image, "paste", [Ref(small), [5, 2]], {}, approval="once")
        self.assertIsNone(s.value(mutation))
        self.assertIs(original, s.value(image))
        self.assertIsNot(original, s.value(small))
        self.assertEqual(s.value(small).size, (10, 5))
        s.invoke(image, "putpixel", [[0, 0], (255, 0, 0)], {}, approval="once")
        s.release(small)
        self.assertNotIn(image, s.source())
        pixels = subprocess.check_output(
            [
                sys.executable,
                "-I",
                "-c",
                s.source() + "import sys; sys.stdout.buffer.write(image.tobytes())",
            ]
        )
        self.assertEqual(pixels, original.tobytes())

    def test_denial_and_lifetime(self):
        s = ObjectSession()
        with self.assertRaises(PermissionError):
            s.call("nonexistent", "create", [], {})
        result = s.call("builtins", "list", [], {}, approval="session")
        s.call("builtins", "list", [], {})
        s.revoke()
        with self.assertRaises(PermissionError):
            s.call("builtins", "list", [], {})
        s.release(result)
        with self.assertRaises(ValueError):
            s.value(result)

    def setUp(self):
        self.session = ObjectSession()

    def call(self, module, name, *args, **kwargs):
        return self.session.call(module, name, list(args), kwargs, approval="once")

    def invoke(self, token, name, *args, **kwargs):
        return self.session.invoke(token, name, list(args), kwargs, approval="once")

    def replay(self, assertions):
        subprocess.run(
            [sys.executable, "-I", "-c", self.session.source() + assertions],
            check=True,
            timeout=30,
        )

    def test_leap_day(self):
        day = self.call("datetime", "date", 2024, 2, 29)
        self.assertEqual(
            self.session.value(self.invoke(day, "isoformat")), "2024-02-29"
        )
        self.assertEqual(self.session.value(self.invoke(day, "weekday")), 3)
        later = self.invoke(day, "replace", year=2028)
        self.assertLess(self.session.value(day), self.session.value(later))
        self.replay("assert result_1 < result_4 and result_3 == 3")

    def test_path(self):
        path = self.call("pathlib", "PurePath", "data", "items.csv")
        self.assertEqual(self.session.value(path).parts, ("data", "items.csv"))
        renamed = self.invoke(path, "with_suffix", ".json")
        self.assertEqual(self.session.value(renamed).suffix, ".json")
        self.replay(
            "assert result_1.suffix == '.csv' and result_2.name == 'items.json'"
        )

    def test_counter(self):
        counter = self.call("collections", "Counter", ["apple", "plum", "apple"])
        top = self.invoke(counter, "most_common", 3)
        self.assertEqual(self.session.value(top)[0], ("apple", 2))
        self.assertIsNone(self.session.value(self.invoke(counter, "update", ["pear"])))
        self.assertEqual(self.session.value(counter)["pear"], 1)
        self.replay("assert result_1['pear'] == 1 and result_2[0] == ('apple', 2)")

    @unittest.skipUnless(find_spec("pandas"), "requires pandas")
    def test_data_frame(self):
        records = self.call("json", "loads", '[{"n": 3}, {"n": 1}]')
        table = self.call("pandas", "DataFrame", Ref(records))
        sorted_table = self.invoke(table, "sort_values", "n")
        column = self.invoke(sorted_table, "get", "n")
        self.assertEqual(self.session.value(column).tolist(), [1, 3])
        self.assertEqual(self.session.value(self.invoke(column, "mean")), 2)
        self.replay("assert result_4.tolist() == [1, 3] and result_5 == 2")

    @unittest.skipUnless(find_spec("pint"), "requires pint")
    def test_quantity(self):
        distance = self.call("pint", "Quantity", 2, "meter")
        cm = self.invoke(distance, "to", "cm")
        self.assertEqual(self.session.value(cm).magnitude, 200)
        total = self.call("operator", "add", Ref(cm), Ref(cm))
        self.assertEqual(self.session.value(total).magnitude, 400)
        self.replay(
            "assert result_3.magnitude == 400 and result_3.units == result_2.units"
        )

    def test_alias_cycle_release_and_reset(self):
        s = self.session
        original = self.call("builtins", "list")
        wrapper = self.call("builtins", "dict", nested=[{"x": Ref(original)}])
        alias = self.call("operator", "getitem", Ref(wrapper), "nested")
        self.assertIs(s.value(alias)[0]["x"], s.value(original))
        self.invoke(original, "append", Ref(original))
        self.assertIs(s.value(original)[0], s.value(original))
        with self.assertRaises(ValueError):
            ObjectSession().value(original)
        s.release(original)
        with self.assertRaises(ValueError):
            self.call("builtins", "list", [Ref(original)])
        self.replay("assert result_3[0]['x'] is result_3[0]['x'][0]")
        s.reset()
        self.assertFalse(s.source().strip())
        with self.assertRaises(ValueError):
            s.value(alias)

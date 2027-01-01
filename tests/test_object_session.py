import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from hug._objects import ObjectSession, Ref

from object_catalog import fixtures


def setUpModule():
    fixtures(__name__, "Probe", "login")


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
        self.assertIn(
            "# PIL provided by pillow==", s.source().replace("Pillow", "pillow")
        )
        self.assertIn("# Recorded with Python", s.source())
        pixels = subprocess.check_output(
            [
                sys.executable,
                "-I",
                "-c",
                s.source() + "import sys; sys.stdout.buffer.write(image.tobytes())",
            ]
        )
        self.assertEqual(pixels, original.tobytes())

    def test_export_metadata_snapshot_follows_the_import_set(self):
        session = ObjectSession()
        with patch(
            "hug._objects._environment", return_value=["# Metadata"]
        ) as metadata:
            for value in (4, 9):
                session.call("math", "sqrt", [value], {}, approval="once")
                self.assertIn("# Metadata", session.source())
            self.assertEqual(metadata.call_count, 1)
            session.call("builtins", "abs", [-1], {}, approval="once")
            self.assertIn("# Metadata", session.source())
            self.assertEqual(metadata.call_count, 2)
            session.reset()
            session.call("math", "sqrt", [1], {}, approval="once")
            self.assertIn("# Metadata", session.source())
            self.assertEqual(metadata.call_count, 3)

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

    def test_static_inspection_and_approved_property(self):
        t = self.call(__name__, "Probe")
        self.assertIn("same", self.session.members(t))
        self.assertNotIn("computed", self.session.members(t))
        self.assertNotIn("password", self.session.members(t))
        self.assertNotIn("_private", self.session.members(t))
        with self.assertRaises(ValueError):
            self.invoke(t, "computed")
        self.assertEqual(self.session.value(t).count, 0)
        answer = self.call("builtins", "getattr", Ref(t), "computed")
        self.assertEqual(self.session.value(answer), 42)
        self.assertEqual(self.session.value(t).count, 1)
        same = self.invoke(t, "same")
        self.assertIs(self.session.value(t), self.session.value(same))
        self.session.release(t)
        self.assertEqual(self.session.value(same).count, 1)

    def test_failed_mutation_blocks_inaccurate_export(self):
        t = self.call(__name__, "Probe")
        with self.assertRaisesRegex(RuntimeError, "may have changed") as failure:
            self.invoke(t, "fail")
        self.assertNotIn("private detail", str(failure.exception))
        self.assertEqual(self.session.value(t).count, 1)
        with self.assertRaisesRegex(RuntimeError, "Reset"):
            self.session.source()
        prefix = self.session.source(prefix=True)
        self.assertIn("result_1.fail raised ValueError", prefix)
        self.assertNotIn("private detail", prefix)
        self.session.reset()
        with self.assertRaises(ValueError):
            self.session.source(prefix=True)
        self.assertFalse(self.session.source().strip())

    def test_exception_name_cannot_inject_code_into_prefix(self):
        t = self.call(__name__, "Probe")
        with self.assertRaisesRegex(RuntimeError, "raised Exception"):
            self.invoke(t, "malformed")
        prefix = self.session.source(prefix=True)
        self.assertNotIn("injected", prefix)
        self.assertNotIn("injected", str(self.session.history()))
        compile(prefix, "<prefix>", "exec")

    def test_argument_shape_is_checked_without_grant_or_history(self):
        s = self.session
        t = self.call(__name__, "Probe")
        script = s.source()
        for args, kwargs in (
            ([], {"item": 1, "flag": True}),
            ([1], {}),
            ([1, 2], {"more": 3, "flag": False}),
            ([1, 2, 3], {"flag": True}),
            ([1], {"flag": True, "other": 4}),
        ):
            with self.assertRaisesRegex(TypeError, "not run"):
                s.invoke(t, "accept", args, kwargs, approval="session")
            self.assertEqual(s.source(), script)
            self.assertEqual(len(s.history()), 1)
        self.assertEqual(s.value(t).count, 0)
        with self.assertRaises(PermissionError):
            s.invoke(t, "accept", [1], {"flag": False})
        self.invoke(t, "accept", 1, flag=True)
        self.invoke(t, "accept", 1, 2, flag=False)
        self.assertEqual(s.value(t).count, 2)
        # The positional-only name can also appear in **kwargs.
        answer = self.invoke(t, "flexible", 2, 3, item=4)
        self.assertEqual(s.value(answer), (2, (3,), {"item": 4}))

    def test_approval_scope_and_replacement(self):
        s = self.session
        t = self.call(__name__, "Probe")
        other = self.call(__name__, "Probe")
        s.invoke(t, "same", [], {}, approval="session")
        s.invoke(t, "same", [], {})
        with self.assertRaises(PermissionError):
            s.invoke(other, "same", [], {})
        with self.assertRaises(PermissionError):
            s.invoke(t, "fail", [], {})
        with (
            patch.object(Probe, "same", Probe.fail),
            self.assertRaises(PermissionError),
        ):
            s.invoke(t, "same", [], {})
        self.assertEqual(s.value(t).count, 0)
        with self.assertRaises(PermissionError):
            s.invoke(t, "same", [], {})
        s.call("math", "sqrt", [9], {}, approval="session")
        with (
            patch.dict(sys.modules, {"math": None}),
            self.assertRaises(PermissionError),
        ):
            s.call("math", "sqrt", [4], {})
        s.reset()
        with self.assertRaises(PermissionError):
            s.call("math", "sqrt", [4], {})

    def test_denials_before_execution(self):
        with self.assertRaisesRegex(ModuleNotFoundError, "dependencies"):
            self.call("missing_hug_object_dependency", "create")
        with self.assertRaises(ValueError):
            self.call("builtins", "dict", user={"password": "hidden"})
        with self.assertRaises(ValueError):
            self.call(__name__, "login", "hidden")
        with self.assertRaises(ValueError):
            self.session.call(
                "builtins", "str", ["hidden"], {}, approval="once", label="x; pass"
            )
        with self.assertRaises(TypeError):
            self.call("builtins", "list", Probe())
        self.assertFalse(self.session.source().strip())

    def test_limit_and_process(self):
        s = ObjectSession(limit=1)
        first = s.call("builtins", "list", [], {}, approval="once")
        with (
            patch("hug._objects.os.getpid", return_value=-1),
            self.assertRaises(RuntimeError),
        ):
            s.value(first)
        s.release(first)
        with self.assertRaisesRegex(RuntimeError, "limit"):
            s.call("builtins", "list", [], {}, approval="once")
        s.reset()
        s.call("builtins", "list", [], {}, approval="once")

    def test_busy_session_does_not_queue_mutation(self):
        t = self.call("threading", "Event")
        event = self.session.value(t)
        event_wait = event.wait
        entered = threading.Event()
        with (
            patch.object(
                event, "wait", side_effect=lambda: (entered.set(), event_wait(5))[1]
            ),
            ThreadPoolExecutor(1) as pool,
        ):
            pending = pool.submit(self.invoke, t, "wait")
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaisesRegex(RuntimeError, "busy"):
                    self.invoke(t, "set")
            finally:
                event.set()
            self.assertTrue(self.session.value(pending.result()))

    def test_changed_origin_loses_approval(self):
        s = self.session
        with tempfile.TemporaryDirectory() as temp:
            origin = Path(temp, "sample.py")
            origin.write_text("# original")
            with patch.object(sys.modules[__name__], "__file__", str(origin)):
                s.call(__name__, "Probe", [], {}, approval="session")
                origin.write_text("# new revision")
                with self.assertRaises(PermissionError):
                    s.call(__name__, "Probe", [], {})

    def test_edit_source_and_quote_literals(self):
        s = self.session
        quoted = "x')\nraise AssertionError()\n#"
        s.call(
            "builtins",
            "dict",
            [],
            {"note": quoted, "items": (b"x",)},
            approval="once",
            label="row",
        )
        self.replay(f"assert row == {{'note': {quoted!r}, 'items': (b'x',)}}")
        edited = s.source().replace("b'x'", "b'y'")
        subprocess.run(
            [sys.executable, "-I", "-c", edited + "assert row['items'] == (b'y',)"],
            check=True,
            timeout=30,
        )
        with self.assertRaises(ValueError):
            s.call("builtins", "list", [], {}, approval="once", label="row")
        with self.assertRaises(ValueError):
            s.call("builtins", "list", [], {}, approval="once", label="builtins")

    def test_source_budget_checked_before_mutation(self):
        t = self.call("builtins", "list")
        with self.assertRaisesRegex(ValueError, "too large"):
            self.invoke(t, "append", "😀" * 200000)
        self.assertEqual(self.session.value(t), [])
        self.replay("assert result_1 == []")

    def test_attribute_access_requires_specific_public_selection(self):
        probe = self.call(__name__, "Probe")
        with self.assertRaises(ValueError):
            self.call("builtins", "getattr", Ref(probe), "_private")
        with self.assertRaises(PermissionError):
            self.session.call(
                "builtins", "getattr", [Ref(probe), "computed"], {}, approval="session"
            )
        self.assertEqual(self.session.value(probe).count, 0)


def login(password):
    raise AssertionError("should not execute")


class Probe:
    count = 0

    def __dir__(self):
        raise AssertionError("no dynamic discovery")

    def __repr__(self):
        raise AssertionError("no implicit representation")

    def _private(self):
        return None

    def password(self):
        return None

    def same(self):
        return self

    @property
    def computed(self):
        self.count += 1
        return 42

    def accept(self, item, /, more=0, *, flag):
        self.count += 1

    def flexible(self, item, /, *args, **kwargs):
        return item, args, kwargs

    def malformed(self):
        raise type("Bad\nraise Exception('injected')", (Exception,), {})()

    def fail(self):
        self.count += 1
        raise ValueError("private detail")

"""Failed calls stay visible even when the corrected script is safe to export."""

import codecs
import decimal
import subprocess
import sys
import unittest
from datetime import date, tzinfo

from hug._objects import CallFailed, IncompleteSource, ObjectSession, Ref
from hug._workflow_function import draft

from object_catalog import fixtures


def setUpModule():
    fixtures(__name__, "Calendar", "Year", "Zone")


class Calendar(date):
    def replace(self, **kwargs):
        self.changed = True
        raise ValueError


class ScalarLookalike(type):
    def __eq__(cls, other):
        return other is int or other is cls

    __hash__ = type.__hash__


class Year(metaclass=ScalarLookalike):
    def __index__(self):
        self.used = True
        return 2025


class Zone(tzinfo):
    def utcoffset(self, dt):
        self.used = True
        raise ValueError


class ImmutableRecovery(unittest.TestCase):
    def setUp(self):
        self.session = ObjectSession()

    def call(self, module, name, *args, **kwargs):
        return self.session.call(module, name, list(args), kwargs, approval="once")

    def blocked(self, token, name, *args, **kwargs):
        with self.assertRaisesRegex(CallFailed, "may have changed"):
            self.session.invoke(token, name, list(args), kwargs, approval="once")
        with self.assertRaises(IncompleteSource):
            self.session.source()

    def test_leap_day_correction_exports_and_runs_as_a_function(self):
        s = self.session
        leap = self.call("datetime", "date", 2024, 2, 29)
        year = self.call("builtins", "int", 2025)
        with self.assertRaisesRegex(CallFailed, "ValueError") as failure:
            s.invoke(leap, "replace", [], {"year": Ref(year)}, approval="session")
        self.assertNotIn("may have changed", str(failure.exception))
        with self.assertRaises(PermissionError):
            s.invoke(leap, "replace", [], {"year": 2028})
        corrected = s.invoke(
            leap, "replace", [], {"year": 2028}, approval="once", label="next_leap"
        )
        self.assertEqual(s.value(corrected), date(2028, 2, 29))
        self.assertEqual(s.history()[2]["status"], "failed")
        source = s.source()
        self.assertEqual(source.count(".replace("), 1)
        self.assertIn("next_leap = result_1.replace(year=2028)", source)
        options = draft(source, {"op": "function_options"})["options"]
        self.assertEqual(options["results"], ["result_1", "result_2", "next_leap"])
        function = draft(
            source,
            {
                "op": "function_preview",
                "name": "anniversary",
                "revision": options["revision"],
                "result": "next_leap",
                "projection": "raw",
            },
        )
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                source
                + "\n"
                + function["source"]
                + "\nassert next_leap == anniversary() == datetime.date(2028, 2, 29)",
            ],
            check=True,
            timeout=10,
        )

    def test_scalar_corrections(self):
        for kind, value, method, bad, good, expected in (
            ("str", "pear", "index", "z", "e", 1),
            ("str", "pear", "rindex", "z", "e", 1),
            ("bytes", b"pear", "index", b"z", b"e", 1),
            ("bytes", b"pear", "rindex", b"z", b"e", 1),
            ("range", 3, "index", 4, 2, 2),
            ("int", 256, "to_bytes", 1, 2, b"\x01\x00"),
        ):
            with self.subTest(method=method, kind=kind):
                s = self.session
                token = self.call("builtins", kind, value)
                with self.assertRaises(CallFailed):
                    s.invoke(token, method, [bad], {}, approval="once")
                result = s.invoke(token, method, [good], {}, approval="once")
                self.assertEqual(s.value(result), expected)
                self.assertIn(f".{method}({good!r})", s.source())
                s.reset()

    def test_prior_partial_update_still_blocks_correction(self):
        data = self.call("builtins", "dict")
        leap = self.call("datetime", "date", 2024, 2, 29)
        self.blocked(data, "update", [["fruit", "pear"], ["bad"]])
        self.assertEqual(self.session.value(data), {"fruit": "pear"})
        self.blocked(leap, "replace", year=2025)
        self.session.invoke(leap, "replace", [], {"year": 2028}, approval="once")
        with self.assertRaises(IncompleteSource):
            self.session.source()
        self.assertNotIn("2028", self.session.source(prefix=True))

    def test_mutable_and_iterator_inputs(self):
        for kind in ("list", "iter"):
            with self.subTest(kind=kind):
                self.session.reset()
                sequence = self.call("builtins", kind, [1, 2])
                numbers = self.call("builtins", "range", 3)
                self.blocked(numbers, "index", Ref(sequence))

    def test_user_conversion_during_native_replace(self):
        leap = self.call("datetime", "date", 2024, 2, 29)
        year = self.call(__name__, "Year")
        self.blocked(leap, "replace", year=Ref(year))
        self.assertTrue(self.session.value(year).used)

    def test_subclass_override(self):
        leap = self.call(__name__, "Calendar", 2024, 2, 29)
        self.blocked(leap, "replace", year=2025)
        self.assertTrue(self.session.value(leap).changed)

    def test_timezone_callback_on_exact_datetime(self):
        zone = self.call(__name__, "Zone")
        moment = self.call("datetime", "datetime", 2024, 2, 29, tzinfo=Ref(zone))
        self.blocked(moment, "isoformat")
        self.assertTrue(self.session.value(zone).used)

    def test_reviewed_codec_lookup_can_change_state_even_with_exact_strings(self):
        seen = []

        def lookup(name):
            if name == "fictional_codec":
                seen.append(name)
                raise ValueError

        codecs.register(lookup)
        self.addCleanup(codecs.unregister, lookup)
        text = self.call("builtins", "str", "pear")
        self.blocked(text, "encode", "fictional_codec")
        self.assertEqual(self.session.history()[-1]["replay"], "review")
        self.assertEqual(seen, ["fictional_codec"])

    def test_decimal_context_flags(self):
        with decimal.localcontext() as context:
            context.clear_flags()
            context.traps[decimal.InvalidOperation] = True
            number = self.call("decimal", "Decimal", "-1")
            self.blocked(number, "sqrt")
            self.assertTrue(context.flags[decimal.InvalidOperation])

    def test_unknown_effects_on_exact_string(self):
        text = self.call("builtins", "str", "{")
        self.blocked(text, "format")
        self.assertEqual(self.session.history()[-1]["replay"], "unknown")

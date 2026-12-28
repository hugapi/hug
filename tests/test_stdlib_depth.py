"""Reviewed in-memory forms, exercised through the isolated explorer."""

import unittest

from hug._eligibility import permitted
from hug._explorer import Explorer


class StdlibDepth(unittest.TestCase):
    def setUp(self):
        self.app = Explorer()

    def invoke(self, module, name, **values):
        if self.app.module != module:
            self.app.request({"action": "describe", "module": module})
        return self.app.request(
            {"action": "run", "module": module, "symbol": name, "values": values}
        )

    def test_translate_from_byte_table(self):
        reply = self.invoke("builtins", "bytes.maketrans", frm="ab", to="BA")
        table = reply["bytes"]["hex"]
        self.assertEqual(table, bytes.maketrans(b"ab", b"BA").hex())
        for name, field in (
            ("bytes.translate", "new.o"),
            ("bytearray.translate", "new.ints"),
        ):
            values = {field: "abc!", "delete": "!"}
            translated = self.invoke("builtins", name, table=table, **values)
            self.assertEqual(translated["bytes"]["utf8"], "BAc")
            deleted = self.invoke("builtins", name, table="null", **values)
            self.assertEqual(deleted["bytes"]["utf8"], "abc")
            for bad in ("zz", "ab", "00" * 257):
                error = self.invoke("builtins", name, table=bad, **values)
                self.assertIn("table", error["error"])

    def test_calendar_fields_and_rfc_date(self):
        day = {"new.year": "2024", "new.month": "2", "new.day": "29"}
        clock = {
            "new.hour": "12",
            "new.minute": "30",
            "new.second": "1",
            "new.microsecond": "400",
            "new.fold": "1",
            "new.tzinfo": "+05:30",
        }
        for cls, args in (("date", day), ("time", clock), ("datetime", day | clock)):
            for field, value in args.items():
                name = cls + "." + field[4:]
                with self.subTest(name):
                    reply = self.invoke("datetime", name, **args)
                    expected = "UTC+05:30" if field == "new.tzinfo" else int(value)
                    self.assertEqual(reply.get("result"), expected, reply)
        invalid = self.invoke("datetime", "date.day", **{**day, "new.year": "2023"})
        self.assertIn("day", invalid["error"])
        reply = self.invoke(
            "email.utils", "format_datetime", dt="2024-02-29T12:30+05:30"
        )
        self.assertEqual(reply["result"], "Thu, 29 Feb 2024 12:30:00 +0530")
        self.assertIn(
            "dt", self.invoke("email.utils", "format_datetime", dt="today")["error"]
        )
        self.assertFalse(permitted("email.utils", "formatdate"))
        self.assertFalse(permitted("datetime", "datetime.now"))

    def test_buffer_collection_and_distribution_properties(self):
        for module, name, args, expected in [
            ("builtins", "memoryview.ndim", {"new.obj": "é"}, 1),
            ("builtins", "memoryview.obj", {"new.obj": "é"}, repr("é".encode())),
            ("builtins", "memoryview.readonly", {"new.obj": "é"}, True),
            (
                "collections",
                "deque.maxlen",
                {"new.iterable": "[1,2,3]", "new.maxlen": "2"},
                2,
            ),
            (
                "collections",
                "ChainMap.parents",
                {"new.maps": '[{"a":1},{"a":2}]'},
                "ChainMap({'a': 2})",
            ),
            *[
                (
                    "statistics",
                    "NormalDist." + key,
                    {"new.mu": "3", "new.sigma": "2"},
                    2.0 if key == "stdev" else 3.0,
                )
                for key in ("mean", "median", "mode", "stdev")
            ],
        ]:
            with self.subTest(name):
                reply = self.invoke(module, name, **args)
                self.assertEqual(reply.get("result"), expected, reply)
        self.assertFalse(permitted("builtins", "memoryview.release"))
        self.assertFalse(permitted("collections", "ChainMap.clear"))

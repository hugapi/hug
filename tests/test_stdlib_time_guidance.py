"""Reproducible alternatives to clock, local time and locale operations."""

import unittest
from unittest.mock import patch

from hug._explorer import Explorer
from hug._stdlib_docs import DOCS


class TimeGuidance(unittest.TestCase):
    def setUp(self):
        self.app = Explorer()

    def run_form(self, module, symbol, **values):
        return self.app.request(
            {"action": "run", "module": module, "symbol": symbol, "values": values}
        )

    def test_guidance_preserves_denials_and_reference_text(self):
        for module, alternatives in (
            (
                "datetime",
                {
                    "date.today": "date.fromisoformat",
                    "datetime.today": "datetime.fromisoformat",
                    "datetime.now": "datetime.fromisoformat",
                    "datetime.utcnow": "datetime.fromisoformat",
                    "datetime.strptime": "datetime.fromisoformat",
                    "date.fromtimestamp": "time.gmtime",
                    "datetime.fromtimestamp": "time.gmtime",
                    "datetime.timestamp": "calendar.timegm",
                    "date.strftime": "date.isoformat",
                    "datetime.strftime": "datetime.isoformat",
                    "time.strftime": "time.isoformat",
                },
            ),
            ("time", {"localtime": "time.gmtime", "mktime": "calendar.timegm"}),
        ):
            with patch("hug._explorer.subprocess.run") as launch:
                catalog = self.app.request({"action": "describe", "module": module})
                forms = {s["name"]: s for s in catalog["symbols"]}
                for name, alternative in alternatives.items():
                    with self.subTest(name=name):
                        form = forms[name]
                        self.assertIn(alternative, form["doc"].splitlines()[0])
                        if (module, name) in DOCS:
                            self.assertTrue(form["doc"].partition("\n\n")[2])
                        if module == "time":
                            self.assertEqual(form["doc_source"], "CPython 3.12")
                            self.assertIn(DOCS[module, name].strip(), form["doc"])
                        reply = self.run_form(module, name)
                        self.assertIn("Browse only", reply.get("error", ""), reply)
                launch.assert_not_called()

    def test_fixed_inputs(self):
        day = {"new.year": "2024", "new.month": "2", "new.day": "29"}
        for module, name, values, expected in (
            (
                "datetime",
                "date.fromisoformat",
                {"date_string": "2024-02-29"},
                "2024-02-29",
            ),
            (
                "datetime",
                "datetime.fromisoformat",
                {"date_string": "2024-02-29T12:30+05:30"},
                "2024-02-29 12:30:00+05:30",
            ),
            ("datetime", "date.isoformat", day, "2024-02-29"),
            ("datetime", "datetime.isoformat", day, "2024-02-29T00:00:00"),
            ("datetime", "time.isoformat", {"new.hour": "12"}, "12:00:00"),
            ("time", "gmtime", {"seconds": "0"}, [1970, 1, 1, 0, 0, 0, 3, 1, 0]),
            ("calendar", "timegm", {"tuple": "[1970,1,1,0,0,0]"}, 0),
        ):
            with self.subTest(name=name):
                self.app.request({"action": "describe", "module": module})
                reply = self.run_form(module, name, **values)
                self.assertEqual(reply.get("result"), expected, reply)
                self.assertFalse(reply["truncated"])

    def test_correct_invalid_day(self):
        self.app.request({"action": "describe", "module": "datetime"})

        def parse(value):
            return self.run_form("datetime", "date.fromisoformat", date_string=value)

        self.assertIn("error", parse("2023-02-29"))
        self.assertEqual(parse("2024-02-29")["result"], "2024-02-29")

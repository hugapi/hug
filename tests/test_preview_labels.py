"""Readable labels on paged private results, with no new public projection."""

import datetime as dt
import io
import json
import unittest
from collections import OrderedDict, deque
from fractions import Fraction
from importlib.util import find_spec
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from hug._explorer_call import _present
from hug._local_result import local_result
from hug._presentation_objects import present


class PreviewLabels(unittest.TestCase):
    def test_exact_types(self):
        self.assertEqual(present(Fraction(2, 6))["text"], "1/3")
        self.assertEqual(present(UUID(int=1))["text"], str(UUID(int=1)))
        values = OrderedDict([("queue", deque([2, 4])), ("token", "HIDDEN")])
        view = json.dumps(present(values))
        self.assertIn("queue", view)
        self.assertIn("4", view)
        self.assertNotIn("HIDDEN", view)

        class Unknown(deque):
            def __iter__(self):
                self.fail()

        self.assertEqual(present(Unknown())["kind"], "opaque")

    @unittest.skipUnless(find_spec("pandas"), "requires pandas")
    def test_labels(self):
        import pandas as pd

        frame = pd.DataFrame({"day": ["Tue", "Tue", "Wed"], "units": [2, 3, 7]})
        self.assertEqual(present(frame)["columns"], ["day", "units"])
        summary = present(frame.describe())
        self.assertEqual(summary["rows"][1][0], "mean")
        by_day = present(frame.groupby("day").sum(), offset=1)
        self.assertEqual(by_day["columns"], ["day", "units"])
        self.assertEqual(by_day["rows"], [["Wed", "7"]])
        idx = pd.MultiIndex.from_tuples(
            [("Lima", "HIDDEN")], names=["city", "password"]
        )
        view = present(pd.DataFrame({"units": [2]}, index=idx))
        self.assertEqual(view["rows"], [["Lima", "2"]])
        self.assertNotIn("HIDDEN", json.dumps(view))
        self.assertNotIn("HIDDEN", json.dumps(present(pd.Series([3], index=idx))))
        dates = pd.date_range("2024-01-01", periods=2)
        self.assertIn("2024-01-02", present(dates)["rows"][1][1])
        self.assertIn(
            "2024-01-01", present(pd.DataFrame({"date": dates}))["rows"][0][0]
        )
        self.assertEqual(present(pd.NaT)["text"], "NaT")
        self.assertIn("day", present(pd.Timedelta(days=1))["text"])

    @unittest.skipUnless(find_spec("numpy"), "requires numpy")
    def test_matrix(self):
        import numpy as np

        view = present(np.arange(4).reshape(2, 2), offset=1)
        self.assertEqual(view["columns"], ["Row", "0", "1"])
        self.assertEqual(view["rows"], [["1", "2", "3"]])
        self.assertEqual(len(present(np.zeros((90, 100)))["rows"]), 20)

    @unittest.skipUnless(find_spec("PIL"), "requires Pillow")
    def test_reopen(self):
        from PIL import Image

        stream = io.BytesIO()
        Image.new("RGB", (4, 6), "red").save(stream, "PNG")
        with Image.open(stream) as image:
            before = _present(image)
            self.assertIn("png", present(image))
            self.assertIn("png", local_result(image)["preview"])
            self.assertEqual(_present(image), before)

    @unittest.skipUnless(find_spec("httpx"), "requires httpx")
    def test_web_values_never_fetch_or_reveal_credentials(self):
        from httpx import URL, QueryParams

        for value, expected in [
            (URL("https://example.org/a b"), "https://example.org/a%20b"),
            (
                QueryParams([("fruit", "red apple"), ("fruit", "pear")]),
                "fruit=red+apple&fruit=pear",
            ),
        ]:
            self.assertEqual(local_result(value)["result"], expected)
            self.assertEqual(present(value)["text"], expected)
            self.assertTrue(_present(value)["truncated"])
        for value in (
            URL("https://user:HIDDEN@example.org"),
            URL("https://example.org/?a=HIDDEN"),
            URL("https://example.org/#HIDDEN"),
            QueryParams({"api_key": "HIDDEN"}),
            QueryParams({"note": "Bearer HIDDEN"}),
        ):
            self.assertNotIn("HIDDEN", json.dumps(local_result(value)))
            self.assertNotIn("HIDDEN", json.dumps(present(value)))

    @unittest.skipUnless(find_spec("attrs"), "requires attrs")
    def test_numeric_constraints_do_not_format_unknown_bounds(self):
        from attrs import validators

        for check in (validators.ge, validators.gt, validators.le, validators.lt):
            rule = check(12)
            self.assertEqual(present(rule)["text"], repr(rule))
            self.assertEqual(local_result(rule)["result"], repr(rule))

        class Surprise:
            def __str__(self):
                raise AssertionError

        self.assertEqual(present(validators.ge(Surprise()))["kind"], "opaque")

    def test_zoned_calendar_preserves_both_sides_of_a_clock_change(self):
        try:
            zone = ZoneInfo("America/New_York")
        except ZoneInfoNotFoundError:
            self.skipTest("requires time zone data")
        clock = dt.time(1, 30, tzinfo=zone)
        self.assertEqual(present(clock)["text"], "01:30:00 · offset needs a date")
        first = dt.datetime(2025, 11, 2, 1, 30, tzinfo=zone)
        second = first.replace(fold=1)
        for event, offset in [(first, "-04:00"), (second, "-05:00")]:
            expected = "2025-11-02T01:30:00" + offset
            self.assertEqual(present(event)["text"], expected)
            self.assertEqual(present({"event": event})["rows"], [["event", expected]])
            self.assertEqual(local_result(event)["result"], str(event))
            self.assertEqual(_present(event)["result"], str(event))

    def test_calendar_never_probes_subclasses_or_unknown_zones(self):
        calls = []

        def fail(*args):
            calls.append("called")
            raise AssertionError

        class UnknownZone(dt.tzinfo):
            utcoffset = dst = tzname = fail

        class Custom(dt.datetime):
            isoformat = __str__ = __repr__ = fail
            tzinfo = property(fail)

        for value in (
            Custom(2025, 4, 3),
            dt.datetime(2025, 4, 3, tzinfo=UnknownZone()),
            dt.time(8, 30, tzinfo=UnknownZone()),
        ):
            present(value)
            present([{"event": value}])
        self.assertEqual(calls, [])

    @unittest.skipUnless(find_spec("pendulum"), "requires pendulum")
    def test_calendar_uses_iso_without_changing_one_call_format(self):
        import pendulum

        event = pendulum.datetime(2024, 2, 29)
        self.assertEqual(present(event)["text"], "2024-02-29T00:00:00+00:00")
        self.assertEqual(local_result(event)["result"], "2024-02-29 00:00:00+00:00")
        clock = pendulum.time(7, 8, 9, 123456)
        self.assertEqual(
            present(clock), {"kind": "temporal", "text": "07:08:09.123456"}
        )
        self.assertEqual(present(event.date())["text"], "2024-02-29")
        self.assertEqual(
            present([{"start": event, "day": event.date(), "alarm": clock}])["rows"],
            [["2024-02-29T00:00:00+00:00", "2024-02-29", "07:08:09.123456"]],
        )

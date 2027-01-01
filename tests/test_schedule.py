"""Fictional workshop dates. No timers, wall clock reads or network calls."""

import unittest
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from hug.schedule import date_range, instant, next_due

import hug


class Schedule(unittest.TestCase):
    def zone(self, name="America/Los_Angeles"):
        try:
            return ZoneInfo(name)
        except ZoneInfoNotFoundError:
            self.skipTest("No local zone information")

    def test_local_time_requires_a_single_instant(self):
        zone = self.zone()
        with self.assertRaisesRegex(ValueError, "does not exist"):
            instant(datetime(2026, 3, 8, 2, 15), zone=zone, occurrence="later")
        local = datetime(2026, 11, 1, 1, 15)
        with self.assertRaisesRegex(ValueError, "twice"):
            instant(local, zone=zone)
        first = instant(local, zone=zone, occurrence="earlier")
        later = instant(local, zone=zone, occurrence="later")
        self.assertEqual(first, datetime(2026, 11, 1, 8, 15, tzinfo=UTC))
        self.assertEqual(later - first, timedelta(hours=1))
        self.assertEqual(
            next_due(first.astimezone(zone), every=timedelta(hours=1), after=first),
            later,
        )
        self.assertEqual(
            next_due(
                first.astimezone(zone),
                every=timedelta(hours=1),
                after=later.astimezone(zone),
            ),
            later + timedelta(hours=1),
        )

    def test_non_hour_transition_and_skipped_civil_date(self):
        island = self.zone("Australia/Lord_Howe")
        args = {"local": datetime(2026, 4, 5, 1, 45), "zone": island}
        self.assertEqual(
            instant(**args, occurrence="later") - instant(**args, occurrence="earlier"),
            timedelta(minutes=30),
        )
        with self.assertRaisesRegex(ValueError, "does not exist"):
            date_range(
                date(2011, 12, 30), date(2011, 12, 30), zone=self.zone("Pacific/Apia")
            )

    def test_inclusive_days_and_exclusive_upper_bound(self):
        @dataclass
        class Work:
            started: datetime

        for day, hours in (
            (date(2026, 3, 8), 23),
            (date(2026, 11, 1), 25),
            (date(2028, 2, 29), 24),
        ):
            lo, hi = date_range(day, day, zone=self.zone())
            self.assertEqual(hi - lo, timedelta(hours=hours))
            events = hug.store.memory().collection("events", Work)
            for stamp in (
                lo,
                lo - timedelta(microseconds=1),
                hi,
                hi - timedelta(microseconds=1),
            ):
                events.add(Work(stamp))
            page = events.recent(
                between={"started": (lo, hi)}, order_by="started", oldest_first=True
            )
            self.assertEqual(
                list(page.items), [Work(lo), Work(hi - timedelta(microseconds=1))]
            )

    def test_recurrence_preserves_anchor_without_drift(self):
        start = datetime(2000, 1, 1, tzinfo=UTC)
        for period in (1, 89, 3600000000, 86400000000):
            step = timedelta(microseconds=period)
            for elapsed in (-1, 0, 1, period - 1, period, 10**16):
                after = start + timedelta(microseconds=elapsed)
                got = next_due(start, every=step, after=after)
                self.assertGreater(got, after)
                self.assertLessEqual(got - step, after)
                self.assertEqual((got - start) % step, timedelta(0))
        self.assertEqual(next_due(start, every=step, after=start - 5 * step), start)

    def test_no_implicit_zone_or_wrapping_at_calendar_limits(self):
        day = date(2028, 2, 29)
        local = datetime(2028, 2, 29, 12)
        start = local.replace(tzinfo=UTC)
        self.assertEqual(
            hug.schedule.instant(local, zone=timezone(timedelta(hours=4))),
            start - timedelta(hours=4),
        )
        with self.assertRaises(TypeError):
            instant(local, zone=None)
        for operation in (
            lambda: instant(start, zone=UTC),
            lambda: instant(local, zone=UTC, occurrence="first"),
            lambda: instant(datetime.min, zone=timezone(timedelta(hours=5))),
            lambda: date_range(day, date.min, zone=UTC),
            lambda: date_range(day, date.max, zone=UTC),
            lambda: next_due(start, every=timedelta(0), after=start),
            lambda: next_due(start, every=timedelta(1), after=local),
            lambda: next_due(
                start, every=timedelta(1), after=datetime.max.replace(tzinfo=UTC)
            ),
        ):
            with self.assertRaises(ValueError):
                operation()

"""Installed Hug, independent clients and a disposable fictional Household Clock."""

import importlib.util
import tempfile
import unittest
from contextlib import chdir
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import patch

import hug

APP = Path(__file__).resolve().parents[1] / "examples/household_clock/app.py"


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 4, 12, 12, tzinfo=UTC).astimezone(tz)


class Calendar(date):
    @classmethod
    def today(cls):
        return Clock.now().date()


def reopen():
    spec = importlib.util.spec_from_file_location("clock", APP)
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    app.datetime = Clock
    app.date = Calendar
    return app


class RelationshipTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.app = reopen()

    def read_during_first_log(self, read):
        writer = reopen()
        snapshots = self.app.events.snapshots

        def commit_then_read(*args, **kwargs):
            writer.create_activity("Water", repeat=30)
            writer.record(writer.catalog().items[0]["entry"])
            return snapshots(*args, **kwargs)

        with patch.object(self.app.events, "snapshots", commit_then_read):
            return read().items

    def test_new_link_during_timer_refresh(self):
        (row,) = self.read_during_first_log(self.app.timers)
        self.assertEqual(row["activity"], "Water")
        self.assertTrue(row["status"].startswith("Due "))

    def test_new_link_during_timeline_refresh(self):
        (row,) = self.read_during_first_log(self.app.timeline)
        self.assertEqual((row["activity"], row["logs"]), ("Water", 1))

    def test_missing_activity_cannot_be_stored(self):
        app = self.app
        app.create_activity("Water")
        key = app.catalog().items[0]["entry"]
        app.record(key)
        (saved,) = app.events.snapshots().items
        with self.assertRaises(hug.store.Conflict):
            app.events.update(saved.id, saved.revision, activity=key + 1)
        self.assertEqual(app.events.get(saved.id), saved)

    def test_repeated_activity_across_event_pages(self):
        app = self.app
        app.create_activity("Water", unit="L", repeat=30)
        key = app.catalog().items[0]["entry"]
        with app.db.transaction():
            for _ in range(101):
                app.record(key, quantity="0.1")
        (row,) = app.timeline().items
        self.assertEqual((row["logs"], row["amount"]), (101, "10.1"))
        (due,) = app.timers().items
        self.assertEqual(due["activity"], "Water")

    def test_rename_reuse_and_finish_old_timer(self):
        app = self.app
        app.create_activity("Paint", unit="ml", minutes=10)
        original = app.catalog().items[0]
        key = original["entry"]
        app.record(key, quantity="120")
        app.record(key, action="Start", minutes_ago=15)
        timer = app.recent().items[0]

        def history():
            return [
                (s.id, s.revision, vars(s.record)) for s in app.events.snapshots().items
            ]

        before = history()
        app.change_activity(**dict(original, name="Glaze", unit="L", minutes=30))
        app.create_activity("Paint", unit="ml")
        other = app.catalog().items[0]["entry"]
        self.assertNotEqual(key, other)
        with self.assertRaisesRegex(hug.InputError, "Refresh"):
            app.change_activity(**dict(original, name="Stale"))
        with self.assertRaises(hug.InputError):
            app.change_activity(**dict(app.catalog().items[0], name="GLAZE"))
        app = reopen()
        self.assertEqual(history(), before)
        self.assertEqual(
            app.timers().items[0], {"activity": "Glaze", "status": "300 s over"}
        )
        edit = {k: v for k, v in timer.items() if k not in ("activity", "unit")}
        edit.update(state="Done", review="Checked", note="Cabinet", quantity="-2")
        with self.assertRaisesRegex(hug.InputError, "ml"):
            app.correct(**edit)
        self.assertEqual(history(), before)
        edit["quantity"] = "150"
        app.correct(**edit)
        with self.assertRaisesRegex(hug.InputError, "Refresh"):
            app.correct(**edit)
        app.record(key, quantity="0.25")
        app.record(other, quantity="50")

        app = reopen()
        self.assertEqual(
            [s.record.activity for s in app.events.snapshots().items],
            [other, key, key, key],
        )
        self.assertEqual(
            [row["activity"] for row in app.recent().items],
            ["★ Paint", "★ Glaze", "★ Glaze", "★ Glaze"],
        )

        def totals(**filters):
            return [
                (row["activity"], row["unit"], row["logs"], row["amount"])
                for row in app.timeline(**filters).items
            ]

        self.assertEqual(
            totals(),
            [
                ("Glaze", "L", 1, "0.25"),
                ("Glaze", "ml", 2, "270"),
                ("Paint", "ml", 1, "50"),
            ],
        )
        self.assertEqual(
            totals(review="Checked", notes="With note"), [("Glaze", "ml", 1, "150")]
        )
        self.assertFalse(totals(review="Checked", notes="No note"))


if __name__ == "__main__":
    unittest.main()

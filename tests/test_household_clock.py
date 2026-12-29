"""Run against installed Hug with only a disposable fictional journal."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import time
import unittest
from contextlib import chdir
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import hug

APP = Path(__file__).resolve().parents[1] / "examples/household_clock/app.py"


class ClockTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        spec = importlib.util.spec_from_file_location("clock", APP)
        self.app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.app)
        self.app.create_activity("Paint", unit="ml")
        self.activity = self.app.activities.snapshots().items[0].id

    def test_installed_readers_follow_continuations(self):
        shutil.copyfile(APP, "app.py")
        hug_cli = Path(sysconfig.get_path("scripts")) / (
            "hug.exe" if os.name == "nt" else "hug"
        )

        def run(reader, *args, refused=None):
            result = subprocess.run(
                [hug_cli, "run", f"app.py:{reader}", *args],
                env=dict(os.environ, HOME=str(Path.cwd()), HUG_PYTHON=sys.executable),
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if refused:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"{refused} (input_error)", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                return None
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        self.app.create_activity("Water")
        water = self.app.catalog().items[0]["entry"]
        for key in (self.activity, water):
            self.app.record(key, action="Start")
        for reader, column, expected in (
            ("catalog", "name", ["Water", "Paint"]),
            ("recent", "activity", ["★ Water", "★ Paint"]),
            ("timers", "activity", ["Water", "Paint"]),
        ):
            with self.subTest(reader=reader):
                first = run(reader, "--limit", "1")
                self.assertEqual(len(first["items"]), 1)
                cursor = first["next_cursor"]
                self.assertIsInstance(cursor, str)
                last = run(reader, "--cursor", cursor, "--limit", "1")
                self.assertIsNone(last["next_cursor"])
                rows = first["items"] + last["items"]
                self.assertEqual([row[column] for row in rows], expected)
        self.assertEqual(
            run("timeline", "--review", "Checked"), {"items": [], "next_cursor": None}
        )
        run("timeline", "--cursor", "next", refused="cursor")
        run("recent", "--limit", "101", refused="limit")

    def test_reject_invalid_paging_without_hiding_store_failures(self):
        app = self.app
        for read in (app.catalog, app.recent, app.timers, app.timeline):
            for cursor in ("", "next", "-1", "0", "01", "９", "9" * 5000, 1):
                with self.subTest(reader=read.__name__, cursor=str(cursor)[:8]):
                    with self.assertRaises(hug.InputError) as refused:
                        read(cursor=cursor)
                    self.assertEqual(refused.exception.field, "cursor")
            for limit in (0, -1, True, "1"):
                with self.subTest(reader=read.__name__, limit=limit):
                    with self.assertRaises(hug.InputError) as refused:
                        read(limit=limit)
                    self.assertEqual(refused.exception.field, "limit")
        for read in (app.catalog, app.recent):
            with self.assertRaisesRegex(hug.InputError, "limit"):
                read(limit=101)
            with self.assertRaisesRegex(hug.InputError, "cursor"):
                read(cursor="999")
        with (
            patch.object(app.events, "snapshots", side_effect=ValueError("schema")),
            self.assertRaisesRegex(ValueError, "schema"),
        ):
            app.recent(cursor="1")

    def test_add_review_to_existing_events(self):
        @dataclass
        class PreviousEvent:
            activity: self.app.ActivityID
            started: datetime
            finished: datetime | None
            unit: str
            quantity: str
            note: str
            state: str
            minutes: int

        old = self.app.db.collection("events", PreviousEvent)
        instant = datetime(2024, 1, 1, tzinfo=UTC)
        old.add(
            PreviousEvent(self.activity, instant, instant, "ml", "120", "", "Done", 0)
        )
        first = old.snapshots().items[0]
        old.update(first.id, first.revision, note="Cabinet")
        before = old.get(first.id)
        events = self.app.events
        plan = events.plan_migration()
        self.assertEqual((plan.fields, plan.records), (("review",), 1))
        with self.assertRaisesRegex(ValueError, "backup"):
            events.migrate()
        self.assertEqual(old.get(first.id), before)
        self.assertEqual(events.migrate(backup="before.sqlite3"), plan)
        after = events.get(first.id)
        self.assertEqual(after.revision, before.revision)
        self.assertEqual(
            vars(after.record), dict(vars(before.record), review="Pending")
        )
        self.assertEqual(self.app.recent().items[0]["activity"], "★ Paint")
        self.assertFalse(events.plan_migration().fields)

    def test_check_finished_timer_and_filter(self):
        self.app.record(self.activity, action="Start")
        row = self.app.recent().items[0]
        edit = {k: v for k, v in row.items() if k not in ("activity", "unit")}
        edit.update(review="Checked", note="Cabinet")
        with self.assertRaisesRegex(hug.InputError, "Finish the timer"):
            self.app.correct(**edit)
        self.assertEqual(self.app.recent().items[0], row)
        edit.update(state="Done", quantity="150")
        self.app.correct(**edit)
        with self.assertRaisesRegex(hug.InputError, "Refresh"):
            self.app.correct(**edit)
        self.app.record(self.activity, quantity="120", note="  ")
        timeline = self.app.timeline
        self.assertEqual(timeline(review="Pending").items[0]["amount"], "120")
        self.assertEqual(timeline(review="Checked").items[0]["amount"], "150")
        self.assertFalse(timeline(review="Checked", notes="No note").items)
        self.assertEqual(sum(int(r["amount"]) for r in timeline().items), 270)

    @unittest.skipUnless(hasattr(time, "tzset"), "requires local timezone switching")
    def test_local_calendar(self):
        self.addCleanup(time.tzset)
        self.enterContext(patch.dict(os.environ, TZ="GMT0IST,M3.5.0/1,M10.5.0/2"))
        time.tzset()
        timeline = self.app.timeline

        def rows(today, **filters):
            calendar = Mock()
            calendar.today.return_value = today
            with patch.object(self.app, "date", calendar):
                return timeline(**filters).items

        def log(instant):
            self.app.events.add(
                self.app.Event(
                    self.activity, instant, instant, "ml", "1", "", "Done", 0
                )
            )

        for day, hours in [(date(2024, 3, 31), 23), (date(2024, 10, 27), 25)]:
            midnight = datetime.combine(day, datetime.min.time()).astimezone(UTC)
            for hour in range(-1, hours + 1):
                log(midnight + timedelta(hours=hour))
            today = rows(day, limit=30)
            self.assertEqual(len(today), hours)
            self.assertEqual(rows(day, cursor="1", limit=1), today[1:2])
            self.assertEqual(today[0]["time"][:2], "00")
            self.assertEqual(today[-1]["time"][:2], "23")
            repeated = [r["time"] for r in today if r["time"].startswith("01")]
            self.assertEqual(
                repeated, ["01:00 IST", "01:00 GMT"] if hours == 25 else []
            )
            self.assertEqual(
                rows(
                    day + timedelta(days=1), period="Day", window="Previous", limit=30
                ),
                today,
            )
        log(datetime(2024, 2, 29, 23, 59, tzinfo=UTC))
        log(datetime(2024, 3, 1, 0, tzinfo=UTC))
        february = rows(date(2024, 3, 1), period="Month", window="Previous")
        self.assertEqual(
            [(r["time"], r["logs"]) for r in february], [("2024-02-29", 1)]
        )
        log(datetime(2023, 12, 31, 22, tzinfo=UTC))
        log(datetime(2024, 1, 1, 0, tzinfo=UTC))
        week = rows(date(2024, 1, 1), period="Week")
        self.assertEqual([r["time"] for r in week], ["2023-12-31", "2024-01-01"])


if __name__ == "__main__":
    unittest.main()

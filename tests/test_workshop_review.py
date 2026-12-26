"""Run the standalone journal report against disposable installed projects."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from test_runtime import HUG, request, server

JOURNAL = Path(__file__).resolve().parents[1] / "examples/workshop/journal"


class WorkshopReview(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("file.py", "review.py"):
            shutil.copy(JOURNAL / name, self.root)

    def cli(self, *args, code=0):
        result = subprocess.run(
            [HUG, *args],
            check=False,
            cwd=self.root,
            env=dict(
                os.environ, HUG_PYTHON=sys.executable, TZ="EST5EDT,M3.2.0,M11.1.0"
            ),
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result)
        return result.stderr if code else result.stdout.strip()

    def test_empty_day_static_date_control_and_range_error(self):
        fields = json.loads(self.cli("inspect", "review", "--json"))["fields"]
        self.assertEqual(
            [(f["name"], f["control"]) for f in fields],
            [("day", "date"), ("task", "text")],
        )
        self.assertIn("Entries 0", self.cli("run", "review", "2026-11-01"))
        self.assertIn("day", self.cli("run", "review", "9999-12-31", code=2))
        self.assertFalse((self.root / "workshop.sqlite3").exists())

    @unittest.skipUnless(
        hasattr(time, "tzset"), "requires a process-local POSIX timezone"
    )
    def test_occurrences_across_pages_and_twenty_five_hour_day(self):
        # In this test's Eastern time zone the Nov 1 local day spans
        # [04:00 UTC, 05:00 UTC next day). Both local 01:30s count.
        source = """
import sys
from datetime import datetime, UTC
sys.path.insert(0, ".")
from file import entries, Entry

def add(instant, task, quantity):
    occurred = datetime.fromisoformat(instant).replace(tzinfo=UTC)
    recorded = datetime(2026, 11, 2, 7, tzinfo=UTC)
    return entries.add(Entry(task, quantity, "private marker", occurred, recorded))

add("2026-11-01T03:59", "Sand", 1000)
add("2026-11-01T04:00", "Sand", 2)
add("2026-11-01T05:30", "Sand", 3)
add("2026-11-01T06:30", "Sand", 5)
for i in range(100):
    add("2026-11-01T18:00", "Paint", 1)
saved = add("2026-11-02T04:59", "Sand", 4)
entries.update(saved, 1, quantity=7)
add("2026-11-02T05:00", "Sand", 1000)
"""
        subprocess.run(
            [sys.executable, "-IB", "-c", source], cwd=self.root, check=True, timeout=15
        )
        command = ("run", "review", "2026-11-01")
        self.assertEqual(
            self.cli(*command), "2026-11-01 · Entries 104 · Total quantity 117"
        )
        self.assertEqual(
            self.cli(*command, "--task", "Sand"),
            "2026-11-01 · Entries 4 · Total quantity 17",
        )
        self.assertIn("Entries 0", self.cli(*command, "--task", "sand"))

    def test_browser_date_control_and_invalid_day_without_writes(self):
        with server(self.root, "review") as host:
            status, cookie, page = request(host)
            self.assertEqual(status, 200)
            control = re.search(r'<input [^>]*name="day"[^>]*>', page)[0]
            self.assertIn('type="date"', control)
            token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
            form = {"_hug_csrf": token, "day": "2026-02-29", "task": ""}
            headers = {"Cookie": cookie.split(";")[0]}
            status, _, error = request(host, form, **headers)
            self.assertEqual(status, 400)
            self.assertIn("invalid_date", error)
            status, _, result = request(host, dict(form, day="2026-02-28"), **headers)
            self.assertEqual(status, 200)
            self.assertIn("Entries 0", result)
        self.assertFalse((self.root / "workshop.sqlite3").exists())

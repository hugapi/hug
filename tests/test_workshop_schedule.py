"""Schedule from a fresh project across two daylight-saving transitions."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from test_runtime import HUG

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/workshop_schedule"


class WorkshopSchedule(unittest.TestCase):
    def setUp(self):
        try:
            ZoneInfo("America/Los_Angeles")
        except ZoneInfoNotFoundError:
            self.skipTest("requires IANA zone data")
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("file.py", "hug.layout.toml"):
            shutil.copyfile(EXAMPLE / name, self.root / name)

    def command(self, *args, code=0):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            check=False,
            env=dict(os.environ, HUG_PYTHON=sys.executable, TZ="Pacific/Kiritimati"),
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stderr if code else result.stdout.strip()

    def test_choose_each_occurrence_and_restart_with_both_offsets(self):
        self.command("check", "--strict", "file.py")
        self.assertIn(
            "Cannot precede first", self.command("inspect", "file.py", "--data")
        )
        self.assertFalse((self.root / "schedule.sqlite3").exists())
        repeated = "2026-11-01T01:30"
        self.assertIn(
            "occurs twice", self.command("run", "schedule", "Saw", repeated, code=2)
        )
        self.assertIn(
            "does not exist",
            self.command("run", "schedule", "Saw", "2026-03-08T02:15", code=2),
        )
        self.assertIn(
            "same day or later",
            self.command("run", "during", "2026-11-02", "2026-11-01", code=2),
        )
        self.assertEqual(self.command("run", "agenda"), "[]")
        for occurrence in ("later", "earlier"):
            self.command(
                "run", "schedule", occurrence, repeated, "--occurrence", occurrence
            )
        self.command("run", "schedule", "Closing", "2026-11-01T23:59")
        self.command("run", "schedule", "Opening", "2026-11-02T00:00")
        selected = json.loads(self.command("run", "during", "2026-11-01", "2026-11-01"))
        self.assertEqual(
            [item["equipment"] for item in selected], ["earlier", "later", "Closing"]
        )
        self.assertEqual(
            [item["due"] for item in selected[:2]],
            [repeated + ":00-07:00", repeated + ":00-08:00"],
        )
        all_rows = json.loads(self.command("run", "agenda"))
        self.assertEqual(selected, all_rows[:-1])
        self.assertEqual(all_rows[-1]["equipment"], "Opening")

"""Finite properties over declared relations, independent of UI hints."""

import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Literal

import hug
from hug import _native, _worker
from test_runtime import HUG

EXAMPLE = Path(__file__).parents[1] / "examples/workshop_rules/file.py"


@hug.not_before("start", field="end", message="Check end.")
@hug.required_if("flagged", field="notice", message="Add a notice.")
@dataclass
class Visit:
    start: datetime
    end: datetime | None = None
    flagged: bool = False
    notice: str = ""


class Conditions(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_default_binding_preserves_false_and_zero(self):
        @hug.required_if("needed", field="flag", message="Choose either.")
        @hug.required_if("needed", field="quantity", message="Choose a number.")
        def check(
            needed: bool, flag: bool | None = None, quantity: int | None = None
        ) -> str:
            return f"{flag!s}/{quantity!s}"

        self.assertEqual(check(True), "None/None")
        for needed, flag, quantity in itertools.product(
            (True, False), (True, False, None), (0, None)
        ):
            values = {"needed": needed, "flag": flag, "quantity": quantity}
            status, _, body = _worker.fixture_http(check, json.dumps(values))
            if needed and (quantity is None or flag is None):
                self.assertEqual(status, 400, body)
                self.assertEqual(
                    json.loads(body)["errors"][0]["field"],
                    "flag" if flag is None else "quantity",
                )
            else:
                self.assertEqual(status, 200, body)
                self.assertEqual(json.loads(body), check(**values))

    def test_nested_hints_and_authoritative_temporal_property(self):
        calls = []

        def log(visits: list[Visit]) -> int:
            calls.extend(visits)
            return len(visits)

        form_plan = _worker._handler(
            log, _worker.resolved_signature(log), "form", None, lambda x: x
        )
        conditions = form_plan[3][0][2].requirements
        self.assertEqual(
            conditions,
            {
                "end": {"field": "start", "op": "not_before", "message": "Check end."},
                "notice": {
                    "field": "flagged",
                    "op": "true",
                    "message": "Add a notice.",
                },
            },
        )
        form = _native.desktop_form(form_plan)
        start = datetime(2024, 2, 29, 23, 59, 59)
        baseline = {"start": start.isoformat(), "_hug_null.end": "true"}
        for offset, flag, note in itertools.product(
            (-1, 0, 1), ("true", "false"), ("", " \t", "ok")
        ):
            row = {
                "start": start.isoformat(),
                "end": (start + timedelta(seconds=offset)).isoformat(),
                "flagged": flag,
                "notice": note,
            }
            payload = {"visits": [baseline, row]}
            calls.clear()
            form.submit(payload, validate_only=True)
            self.assertEqual(calls, [])
            result = form.submit(payload)
            if offset < 0 or (flag == "true" and not note.strip()):
                self.assertEqual(result["status"], "invalid", result)
                self.assertIn(
                    "visits[1].end" if offset < 0 else "visits[1].notice",
                    result["errors"],
                )
                self.assertFalse(calls)
            else:
                self.assertEqual(result["value"], 2)
                self.assertEqual(len(calls), 2)

    def test_clock_and_calendar_boundaries(self):
        @hug.not_before("start", field="finish", message="Check time.")
        def window(start: time, finish: time):
            return "ok"

        self.assertEqual(window(time(23, 59), time(0, 0)), "ok")
        for finish, status in [("00:00", 400), ("23:59", 200)]:
            self.assertEqual(
                _worker.fixture_http(
                    window, json.dumps({"start": "23:59", "finish": finish})
                )[0],
                status,
            )

    def test_store_uses_current_record_and_absolute_time(self):
        path = self.root / "visits.sqlite3"

        def connect():
            return hug.store.sqlite(path).collection("visits", Visit)

        first, second = connect(), connect()
        at = datetime(2026, 11, 1, 1, 45, tzinfo=timezone(timedelta(hours=-7)))
        later = datetime(2026, 11, 1, 1, 15, tzinfo=timezone(timedelta(hours=-8)))
        invalid = Visit(at, at - timedelta(seconds=1))
        self.assertLess(invalid.end, invalid.start)
        with self.assertRaises(hug.InputError):
            first.add(invalid)
        key = first.add(Visit(at))
        other = first.add(Visit(later))
        stale = second.get(key)
        saved = first.update(key, 1, end=later)
        with self.assertRaises(hug.InputError):
            first.update(key, 2, flagged=True)
        with self.assertRaises(hug.InputError):
            first.update(key, 2, start=later + timedelta(seconds=1))
        with self.assertRaises(hug.store.Conflict):
            second.update(key, stale.revision, end=at)
        self.assertEqual(connect().get(key), saved)
        self.assertEqual(second.get(other).revision, 1)
        self.assertEqual(first.count(), 2)

    def test_choice_and_invalid_declarations(self):
        class Status(Enum):
            DONE = "Done"
            OPEN = "Open"

        @hug.required_if("state", equals="Done", field="note", message="Add note.")
        @dataclass
        class Job:
            state: Status
            note: str = ""

        jobs = hug.store.memory().collection("jobs", Job)
        with self.assertRaises(hug.InputError):
            jobs.add(Job(Status.DONE))
        jobs.add(Job(Status.OPEN))

        @hug.required_if("status", equals="Unknown", field="note", message="Add note.")
        @dataclass
        class Broken:
            status: Literal["Done"]
            note: str = ""

        def save(job: Broken):
            return job.note

        with self.assertRaisesRegex(ValueError, "equals"):
            _worker._fixture_plan(save, "ui", self.fail)
        with self.assertRaisesRegex(ValueError, "equals"):
            hug.store.memory().collection("invalid", Broken)

        @hug.not_before("start", field="end", message="Check.")
        def mismatched(start: date, end: time):
            pass

        with self.assertRaisesRegex(ValueError, "same date"):
            _worker._fixture_plan(mismatched, "ui", self.fail)

    def test_workshop_file_as_written(self):
        shutil.copy(EXAMPLE, self.root / "file.py")

        def run(*args, status=0):
            result = subprocess.run(
                [HUG, *args],
                cwd=self.root,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(result.returncode, status, result)
            return result.stderr if status else result.stdout

        fields = json.loads(run("inspect", "save", "--json"))["fields"]
        self.assertEqual(
            fields[-1]["requirement"],
            {"op": "equals", "field": "job.status", "equals": "Done"},
        )
        self.assertEqual(
            fields[-2]["requirement"], {"op": "not_before", "field": "job.started"}
        )
        self.assertFalse((self.root / "jobs.sqlite3").exists())
        base = ("run", "save", "--job.title", "Desk", "--job.started", "2026-12-12")
        self.assertIn("job.handoff", run(*base, "--job.status", "Done", status=2))
        self.assertIn(
            "job.finished", run(*base, "--job.finished", "2026-12-11", status=2)
        )
        self.assertEqual(json.loads(run("run", "recent")), [])
        self.assertIn(
            "Saved job 1",
            run(*base, "--job.status", "Done", "--job.handoff", "All clear."),
        )
        self.assertEqual(json.loads(run("run", "recent"))[0]["handoff"], "All clear.")

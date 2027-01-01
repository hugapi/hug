"""Bind a named relationship to public dataclass inputs and writes."""

import json
import os
import subprocess
import sys
import unittest
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from hug._invariants import PreconditionError

import hug
from hug import _native, _worker, store
from test_runtime import HUG

ALARM = "Choose a positive duration for an alarm."
START = datetime(2026, 12, 24, 1, tzinfo=UTC)


def _ordered(started, finished):
    return finished is None or finished >= started


def _explained(note, flagged):
    return not flagged or bool(note.strip())


@hug.require(_ordered, field="finished", message="Finish cannot precede start.")
@hug.require(_explained, field="note", message="Explain the flag.")
@dataclass(frozen=True, slots=True)
class Session:
    started: datetime
    finished: datetime | None = None
    flagged: bool = False
    note: str = ""


class RecordRequirements(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "jobs.db"

    def test_nested_defaults_precede_construction_and_invocation(self):
        calls = []

        def timed(minutes, alarm):
            calls.append((minutes, alarm))
            if minutes == 7:
                raise hug.InputError("job.options.alarm", "private-exception")
            if minutes == 8:
                return 1
            return not alarm or minutes > 0

        @hug.require(timed, field="alarm", message=ALARM)
        @dataclass
        class Options:
            minutes: Annotated[int, hug.Range(ge=0)] = 0
            alarm: bool = False

            def __post_init__(self):
                calls.append("constructed")

        @dataclass
        class Job:
            options: Options

        def submit(job: Job) -> int:
            calls.append("called")
            return job.options.minutes

        def exercise(plan):
            send = _native.desktop_form(plan).submit
            values = {"job.options.alarm": "true"}
            self.assertEqual(send(values, validate_only=True)["status"], "ok")
            self.assertEqual(send({"job.options.minutes": "-5"})["status"], "invalid")
            self.assertEqual(calls, [])
            self.assertEqual(send(values)["errors"], {"job.options.alarm": ALARM})
            self.assertEqual(calls, [(0, True)])
            for bad in ("7", "8"):
                failure = send({"job.options.minutes": bad})
                self.assertNotIn("private-exception", str(failure))
                self.assertNotIn(failure["status"], ("invalid", "ok"))
            self.assertEqual(calls, [(0, True), (7, False), (8, False)])
            self.assertEqual(send({"job.options.minutes": "9"})["value"], 9)
            self.assertEqual(calls[-3:], [(9, False), "constructed", "called"])

        _worker._fixture_plan(submit, "ui", exercise)
        calls.clear()
        self.assertEqual(submit(Job(Options(0, True))), 0)
        self.assertEqual(calls, ["constructed", "called"])

    def test_http_relationships_and_conditional_required_text(self):
        calls = []

        def submit(session: Session) -> str:
            calls.append(session)
            return "saved"

        valid = {"started": "2026-12-24T09:00:00", "finished": "2026-12-24T10:00:00"}
        for changed, key in (
            ({"finished": "2026-12-24T08:00:00"}, "finished"),
            ({"flagged": True, "note": "  "}, "note"),
        ):
            status, _, body = _worker.fixture_http(
                submit, json.dumps({"session": valid | changed})
            )
            self.assertEqual(status, 400, body)
            self.assertEqual(json.loads(body)["errors"][0]["field"], "session." + key)
        self.assertEqual(calls, [])
        self.assertEqual(
            _worker.fixture_http(submit, json.dumps({"session": valid}))[0], 200
        )
        self.assertEqual(len(calls), 1)

    def test_store_checks_insert_and_current_correction_atomically(self):
        for db in (store.memory(), store.sqlite(self.path)):
            sessions = db.collection("sessions", Session)
            with self.assertRaises(hug.InputError) as caught:
                sessions.add(Session(START, START - timedelta(seconds=1)))
            self.assertEqual(caught.exception.field, "finished")
            self.assertEqual(sessions.count(), 0)
            id1 = sessions.add(Session(START))
            other = sessions.add(Session(START))
            previous = sessions.snapshots()
            with self.assertRaises(hug.InputError):
                sessions.update(id1, 1, flagged=True)
            self.assertEqual(previous, sessions.snapshots())
            corrected = sessions.update(
                id1, 1, flagged=True, note="repair", finished=START
            )
            self.assertEqual(corrected.revision, 2)
            with self.assertRaises(hug.InputError):
                sessions.update(id1, 2, started=START + timedelta(seconds=1))
            self.assertEqual(sessions.get(id1), corrected)
            self.assertEqual(sessions.count(), 2)
            self.assertEqual(sessions.get(other), previous.items[0])
        self.assertEqual(
            store.sqlite(self.path).collection("sessions", Session).get(id1), corrected
        )

    def test_no_checks_on_replay_stale_or_read_and_no_write_after_failure(self):
        checks = []

        def valid(minutes):
            checks.append(minutes)
            if minutes == 7:
                raise RuntimeError("private-error")
            return minutes > 0

        @hug.require(valid, field="minutes", message="Add minutes.")
        @dataclass
        class Job:
            minutes: int

        @dataclass
        class NamedJob(Job):
            title: str

        jobs = store.sqlite(self.path).collection("jobs", NamedJob)
        job = NamedJob(2, "Repair")
        self.assertEqual(checks, [])
        item = jobs.add(job, operation="task-1")
        before = jobs.get(item)
        self.assertEqual(jobs.add(job, operation="task-1"), item)
        with self.assertRaises(store.Conflict):
            jobs.update(item, 2, minutes=3)
        with self.assertRaises(PreconditionError) as failed:
            jobs.update(item, 1, minutes=7)
        self.assertNotIn("private-error", str(failed.exception))
        self.assertEqual(jobs.get(item), before)
        self.assertEqual(checks, [2, 7])

    def test_migration_requires_consent_and_rollback(self):
        @dataclass
        class Old:
            minutes: int

        checks = []

        def timed(minutes, alarm):
            checks.append(minutes)
            return not alarm or minutes > 0

        @hug.require(timed, field="alarm", message=ALARM)
        @dataclass
        class New(Old):
            alarm: bool = True

        db = store.memory()
        old = db.collection("jobs", Old)
        old.add(Old(2))
        last = old.add(Old(0))
        before = old.snapshots()
        jobs = db.collection("jobs", New)
        plan = jobs.plan_migration()
        with self.assertRaisesRegex(ValueError, "check_requirements=True"):
            jobs.migrate()
        self.assertEqual(checks, [])
        with self.assertRaises(hug.InputError):
            jobs.migrate(check_requirements=True)
        self.assertEqual(checks, [2, 0])
        self.assertEqual(old.snapshots(), before)
        old.update(last, 1, minutes=1)
        self.assertEqual(jobs.migrate(check_requirements=True), plan)
        self.assertEqual(checks, [2, 0, 2, 1])

    def test_invalid_declarations_refuse_unavailable_fields(self):
        @dataclass
        class Job:
            minutes: int
            calculated: int = field(init=False, default=0)

        for predicate, name in (
            (lambda _owner: False, "_owner"),
            (lambda alarm: True, "alarm"),
            (lambda calculated: False, "calculated"),
        ):
            with self.assertRaises(ValueError):
                hug.require(predicate, field=name, message="Refuse.")(Job)

        @hug.require(lambda tags: False, field="tags", message="Select a tag.")
        @dataclass
        class Tagged:
            tags: list[str]

        def save(job: Tagged):
            self.fail("unexpected call")

        with self.assertRaisesRegex(ValueError, "scalar"):
            _worker._fixture_plan(save, "ui", lambda plan: self.fail("unexpected plan"))

    def test_cli_and_inspection_reveal_no_predicate_text_or_calls(self):
        source = """from dataclasses import dataclass
from pathlib import Path
import hug

def _timed(minutes, alarm):
    Path("checked").touch()
    return not alarm or minutes > 0

@hug.require(_timed, field="alarm", message="Start a timer.")
@dataclass
class Job:
    minutes: int
    alarm: bool = False

@hug.post("/save")
def record(job: Job) -> int:
    Path("called").touch()
    return job.minutes

def save(job: Job) -> int:
    return record(job)
"""
        project = self.path.parent
        (project / "file.py").write_text(source, encoding="utf-8")

        def cli(*args, status=0):
            result = subprocess.run(
                [HUG, *args],
                cwd=project,
                check=False,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(result.returncode, status, result)
            return result.stderr if status else result.stdout

        self.assertIn("job.minutes", cli("inspect", "save", "--json"))
        inspected = cli("inspect", "--runtime", "file.py", "--json")
        self.assertEqual(
            json.loads(inspected)["bindings"][0]["preconditions"],
            [["job.minutes", "job.alarm"]],
        )
        self.assertIn(
            "Precondition on job.minutes, job.alarm",
            cli("inspect", "--runtime", "file.py"),
        )
        self.assertNotIn("_timed", inspected)
        self.assertNotIn("Start a timer.", inspected)
        self.assertFalse((project / "checked").exists())
        self.assertFalse((project / "called").exists())
        failure = cli("run", "save", "--job.minutes", "0", "--job.alarm", status=2)
        self.assertIn("job.alarm", failure)
        self.assertIn("Start a timer.", failure)
        self.assertFalse((project / "called").exists())
        self.assertTrue((project / "checked").exists())
        self.assertEqual(
            cli("run", "save", "--job.minutes", "5", "--job.alarm").strip(), "5"
        )
        self.assertTrue((project / "called").exists())

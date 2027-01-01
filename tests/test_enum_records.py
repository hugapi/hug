"""One declaration for typed inputs, public results, snapshots and local state."""

import json
import os
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from dataclasses import dataclass, make_dataclass
from enum import Enum, IntEnum, StrEnum
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from hug._projection import ProjectionError, compile_result

from hug import _native, _snapshot, _worker, store
from test_runtime import HUG


class Station(Enum):
    BENCH = "bench"
    LATHE = "lathe"
    TURNING = LATHE

    @classmethod
    def _missing_(cls, value):
        raise AssertionError("Unrecognized values cannot call user code")

    @property
    def value(self):
        raise AssertionError("Never project arbitrary properties")


class Finish(StrEnum):
    CLEAR = "clear"
    WAX = "wax"


@dataclass(frozen=True, slots=True)
class Task:
    station: Station = Station.TURNING
    finish: Finish | None = None
    status: Literal["ready", "done"] = "ready"
    _internal: str = "private marker"


class EnumRecords(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.folder / "records.sqlite3"

    def test_members_in_python_exact_values_on_wire(self):
        calls = []

        def save(task: Task) -> list[Task]:
            calls.append(task)
            return [task]

        plan = _worker._handler(
            save, _worker.resolved_signature(save), "form", None, lambda x: x
        )
        self.assertEqual(plan[3][0][2], ["bench", "lathe"])
        self.assertEqual(plan[3][0][3], "lathe")
        form = _native.desktop_form(plan)
        self.assertEqual(form.submit({"task.station": "TURNING"})["status"], "invalid")
        self.assertEqual(calls, [])
        result = form.submit(
            {"task.station": "bench", "task.finish": "wax", "task.status": "done"}
        )
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(len(calls), 1)
        self.assertIs(calls[0].station, Station.BENCH)
        self.assertIs(calls[0].finish, Finish.WAX)
        project = compile_result(list[Task])
        self.assertEqual(
            project(calls), [{"station": "bench", "finish": "wax", "status": "done"}]
        )
        for wrong in ("lathe", Finish.WAX):
            with self.assertRaisesRegex(ProjectionError, r"result\[0\].station"):
                project([Task(wrong)])
        with self.assertRaises(ProjectionError):
            compile_result(object)(Finish.CLEAR)

    def test_http_description_does_not_publish_the_choice_catalog(self):
        _, _, schema = _snapshot._shape(list[Task], ["station", "finish"])
        fields = schema["items"]["properties"]
        self.assertEqual(list(fields), ["station", "finish"])
        self.assertEqual(fields["station"], {"type": "string"})
        self.assertEqual(fields["finish"]["anyOf"][0], {"type": "string"})
        self.assertNotIn("lathe", json.dumps(_snapshot._shape(list[Task], None)))

    def test_roundtrip_filters_export_and_corrupt_choice(self):
        jobs = store.sqlite(self.path).collection("jobs", Task)
        for args in ({"station": "lathe"}, {"finish": "wax"}, {"status": "later"}):
            with self.assertRaises(ValueError):
                jobs.add(Task(**args))
        self.assertFalse(self.path.exists())
        key = jobs.add(Task())
        saved = jobs.update(key, 1, finish=Finish.WAX, status="done")
        reopened = store.sqlite(self.path).collection("jobs", Task)
        self.assertIs(reopened.get(key).record.station, Station.LATHE)
        self.assertIs(reopened.get(key).record.finish, Finish.WAX)
        self.assertEqual(reopened.count(where={"station": Station.TURNING}), 1)
        for changes in ({"finish": "wax"}, {"status": "later"}):
            with self.assertRaises(ValueError):
                reopened.update(key, 2, **changes)
        self.assertEqual(reopened.get(key), saved)
        with self.assertRaises(ValueError):
            reopened.count(where={"finish": "wax"})
        with self.assertRaises(ValueError):
            reopened.count(between={"station": (Station.BENCH, Station.LATHE)})
        out = self.folder / "report.json"
        reopened.export_json(out, columns=["station", "finish"])
        self.assertEqual(
            json.loads(out.read_bytes()), [{"station": "lathe", "finish": "wax"}]
        )
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE hug_records SET payload=replace(payload,'lathe','bad')")
        with self.assertRaisesRegex(ValueError, "Invalid stored"):
            reopened.get(key)

    def test_expand_choices_with_backup_and_reject_removal(self):
        db = store.sqlite(self.path)

        class More(Enum):
            SPINDLE = "lathe"
            BENCH = "bench"
            PLANE = "plane"

        @dataclass(frozen=True)
        class Expanded(Task):
            station: More = More.BENCH
            status: Literal["started", "done", "ready"] = "ready"

        original = db.collection("jobs", Task)
        key = original.add(Task())
        expanded = db.collection("jobs", Expanded)
        plan = expanded.plan_migration()
        self.assertEqual(plan, store.Migration(("station", "status"), 1))
        backup = self.folder / "previous.sqlite3"
        self.assertEqual(expanded.migrate(backup=backup), plan)
        self.assertIs(expanded.get(key).record.station, More.SPINDLE)
        self.assertEqual(expanded.get(key).revision, 1)
        expanded.add(Expanded(More.PLANE, status="started"))
        with self.assertRaisesRegex(ValueError, "schema changed"):
            original.add(Task())
        with self.assertRaisesRegex(ValueError, "Only field additions"):
            original.plan_migration()
        self.assertEqual(
            store.sqlite(backup).collection("jobs", Task).get(key).record, Task()
        )

    def test_reject_mixed_and_private_members(self):
        class Bad(IntEnum):
            WRONG = 1

        class Private(Enum):
            _PRIVATE = "hidden"

        for hint in (Bad, Private, Literal["ok", 1]):
            with self.assertRaises((ValueError, TypeError)):
                store.memory().collection(
                    "bad", make_dataclass("Bad", [("kind", hint)])
                )
            with self.assertRaises(ProjectionError):
                compile_result(hint)

    def test_cli_creates_enum_and_reopens_typed_record(self):
        (self.folder / "tasks.py").write_text(
            """
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal
import hug

class Station(StrEnum):
    BENCH = 'bench'
    LATHE = 'lathe'
    SPINDLE = LATHE

@dataclass
class Task:
    station: Station = Station.SPINDLE
    status: Literal['ready','done'] = 'ready'

tasks=hug.store.sqlite('records.sqlite3').collection('tasks',Task)

def record(task: Task):
    assert isinstance(task.station, Station)
    return tasks.add(task)

def recent() -> list[Task]:
    return list(tasks.recent().items)
""",
            encoding="utf-8",
        )

        def run(*args):
            result = subprocess.run(
                [HUG, "run", *args],
                cwd=self.folder,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        run("record")
        run("record", "--task.station", "bench", "--task.status", "done")
        self.assertEqual(
            run("recent"),
            [
                {"station": "bench", "status": "done"},
                {"station": "lathe", "status": "ready"},
            ],
        )

"""Start an actual workshop, change its schema and restore the prior pair."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


class WorkshopRecovery(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.work = root / "workshop"
        self.work.mkdir()
        self.app = self.work / "app.py"
        shutil.copy(ROOT / "examples/workshop_team/app.py", self.app)
        self.original = root / "original"
        self.original.mkdir()
        shutil.copy(self.app, self.original / "app.py")

    def execute(self, script, *, original=False):
        result = subprocess.run(
            [
                sys.executable,
                "-IB",
                "-c",
                'import sys; sys.path.insert(0, ".")\n' + script,
            ],
            check=False,
            cwd=self.original if original else self.work,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_report_migrate_close_restore_against_original_code(self):
        self.execute("""
import app
app.create_project("Cabinet", _actor="Kim")
project = app.projects.snapshots().items[0].id
app.start(project, "Cut", _actor="Jo")
entry = app.sessions.snapshots().items[0]
app.revise(entry.id, entry.revision, "Done", "Private note", _actor="Kim")
app.start(project, "Paint", _actor="Kim")
""")
        display = """
import app, json
print(json.dumps(app.recent(_actor="Kim").items))
"""
        before = json.loads(self.execute(display))
        self.assertEqual([item["revision"] for item in before], [1, 2])
        self.assertEqual(
            self.execute("""
from app import sessions
print(sessions.export_json(
    "tasks.json", columns=["task","started","completed"],where={"started_by":"Jo"}
))
"""),
            "1",
        )
        report = json.loads((self.work / "tasks.json").read_bytes())
        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]["task"], "Cut")
        self.assertEqual(set(report[0]), {"task", "started", "completed"})
        source = self.app.read_text(encoding="utf-8")
        field = "    completed: datetime | None = None"
        self.assertEqual(source.count(field), 1)
        self.app.write_text(
            source.replace(field, field + "\n    finish: str | None = None"),
            encoding="utf-8",
        )
        database = self.work / "workshop.sqlite3"
        unchanged = database.read_bytes()
        self.execute("""
from app import sessions
from hug.store import Migration
assert sessions.plan_migration() == Migration(("finish",), 2)
try:
    sessions.migrate(backup="../original/app.py")
except FileExistsError:
    pass
else:
    raise AssertionError("reused a backup target")
""")
        self.assertEqual(database.read_bytes(), unchanged)
        self.execute("""
from app import sessions
assert sessions.migrate(backup="before-finish.sqlite3").records == 2
assert sessions.count(where={"finish":None}) == 2
""")
        self.assertEqual(json.loads(self.execute(display)), before)
        backup = self.work / "before-finish.sqlite3"
        frozen = backup.read_bytes()
        self.execute("""
from app import sessions
item=sessions.snapshots().items[0]
sessions.update(item.id,item.revision,finish="wax")
""")
        migrated = database.read_bytes()
        self.execute("""
from hug import store
store.sqlite("before-finish.sqlite3").backup("../original/workshop.sqlite3")
""")
        self.assertEqual(json.loads(self.execute(display, original=True)), before)
        self.execute(
            """
from app import sessions, projects, revise
assert sessions.count() == 2 and projects.count() == 1
latest=sessions.snapshots().items[0]
revise(latest.id, latest.revision, "Done", "Handoff", _actor="Jo")
""",
            original=True,
        )
        self.assertEqual(
            json.loads(self.execute(display, original=True))[0]["note"], "Handoff"
        )
        self.assertEqual(database.read_bytes(), migrated)
        self.assertEqual(backup.read_bytes(), frozen)
        self.assertEqual(
            self.execute(
                "import app; print(app.sessions.snapshots().items[0].record.finish)"
            ),
            "wax",
        )

    def test_verified_restore_then_upgrade_both_collections_before_switching(self):
        self.execute("""
from app import create_project, projects, start, sessions, revise
create_project("Cabinet", _actor="Kim")
create_project("Shelf", _actor="Jo")
ids = [item.id for item in projects.snapshots().items]
for i in range(7):
    start(ids[i % 2], "Cut", f"Batch {i}", _actor="Jo")
oldest = sessions.snapshots(limit=7).items[-1]
revise(oldest.id, 1, "Done", "Corrected", _actor="Kim")
""")
        # Compare every saved field, including timestamps, across a page boundary.
        inspect = """
import json
from dataclasses import asdict
from app import db, projects, sessions
assert db.verify(projects, sessions) == {"projects": 2, "sessions": 7}
print(json.dumps([
    [asdict(item) for item in collection.snapshots(limit=10).items]
    for collection in (projects, sessions)
], default=str))
"""
        history = json.loads(self.execute(inspect))
        self.assertEqual(history[1][-1]["revision"], 2)
        self.assertEqual(history[1][-1]["record"]["note"], "Corrected")
        database = self.work / "workshop.sqlite3"
        frozen = database.read_bytes()
        self.execute("""
from hug import store
from app import db, projects, sessions
declarations = (projects, sessions)
archive = db.backup("verified.sqlite3", verify=declarations)
store.sqlite(archive).backup("../original/workshop.sqlite3", verify=declarations)
""")
        archive = self.work / "verified.sqlite3"
        saved = archive.read_bytes()
        self.assertEqual(json.loads(self.execute(inspect, original=True)), history)

        copy = self.original / "app.py"
        code = copy.read_text()
        for field, addition in (
            ("created_by: str", 'location: str = "Bench"'),
            ("completed: datetime | None = None", "finish: str | None = None"),
        ):
            self.assertEqual(code.count(field), 1)
            code = code.replace(field, field + "\n    " + addition)
        copy.write_text(code)
        self.execute(
            """
from app import db, projects, sessions
from hug.store import Migration
assert projects.plan_migration() == Migration(("location",), 2)
assert sessions.plan_migration() == Migration(("finish",), 7)
# Check every link against its target in the upgraded schema.
assert projects.migrate(backup="before-location.sqlite3").records == 2
assert sessions.migrate(backup="before-finish.sqlite3").records == 7
assert projects.count(where={"location": "Bench"}) == 2
assert sessions.count(where={"finish": None}) == 7
""",
            original=True,
        )
        current = json.loads(self.execute(inspect, original=True))
        for items, field in zip(current, ("location", "finish"), strict=True):
            for item in items:
                del item["record"][field]
        self.assertEqual(current, history)

        self.execute(
            """
from app import projects, sessions, revise, start
from hug import InputError, store
latest = sessions.snapshots().items[0]
project = projects.get(latest.record.project)
try:
    projects.delete(project.id, project.revision)
except store.Conflict:
    pass
else:
    raise AssertionError("deleted a referenced project")
revise(latest.id, latest.revision, "Done", "Handoff", _actor="Kim")
try:
    revise(latest.id, latest.revision, "Done", "Older draft", _actor="Jo")
except InputError:
    pass
else:
    raise AssertionError("accepted a stale correction")
start(project.id, "Sand", _actor="Jo")
""",
            original=True,
        )
        self.execute(
            """
from app import db, projects, sessions
assert db.verify(projects, sessions) == {"projects": 2, "sessions": 8}
new, corrected = sessions.snapshots(limit=2).items
assert new.record.project == corrected.record.project and new.record.task == "Sand"
assert corrected.revision == 2 and corrected.record.note == "Handoff"
""",
            original=True,
        )
        self.assertEqual(database.read_bytes(), frozen)
        self.assertEqual(archive.read_bytes(), saved)
        self.assertEqual(json.loads(self.execute(inspect)), history)

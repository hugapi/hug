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
        self.work = Path(self.enterContext(TemporaryDirectory()))
        self.app = self.work / "app.py"
        shutil.copy(ROOT / "examples/workshop_team/app.py", self.app)
        self.original = self.work / "original"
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
    sessions.migrate(backup="original/app.py")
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
store.sqlite("before-finish.sqlite3").backup("original/workshop.sqlite3")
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

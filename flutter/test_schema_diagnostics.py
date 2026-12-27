"""Run with a matching installed core via python -IB flutter/test_schema_diagnostics.py."""

import io
import runpy
import sqlite3
import tempfile
import unittest
from contextlib import chdir, closing, redirect_stderr
from dataclasses import dataclass
from pathlib import Path

import hug
from hug import _worker

runtime = runpy.run_path(str(Path(__file__).with_name("runtime.py")))
READ = {"action": "read", "id": "recent"}
SOURCE = """
import hug
from dataclasses import dataclass

@dataclass
class Task:
    title: str
    minutes: int = 0

_tasks = hug.store.sqlite("private.sqlite3").collection("tasks", Task)

def record(title: str):
    return _tasks.add(Task(title))

def recent() -> list[Task]:
    return list(_tasks.recent().items)
"""
LINK = """
hug.refresh(recent, after=record)
"""
PAGE = """
@hug.page("/")
def home():
    return hug.column(hug.table(recent, columns=["title", "minutes"]))
"""


@dataclass
class Previous:
    title: str


class SchemaDiagnostics(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.path = Path("file.py").resolve()
        self.db = hug.store.sqlite("private.sqlite3")
        self.old = self.db.collection("tasks", Previous)
        self.old.add(Previous("private-canary"))

    def open(self, source):
        self.path.write_text(source)
        module = _worker._load(self.path)
        session = runtime["Session"]()
        return module, session

    def read(self, module, session):
        def load(aw):
            names = None if hasattr(module, "home") else ["record", "recent"]
            runtime["prepare"](session, module, self.path, names, aw, None)
            return session.respond(READ)

        with redirect_stderr(io.StringIO()) as errors:
            result = _worker._async_worker(load)
        return result, errors.getvalue()

    def failure(self, source):
        module, session = self.open(source)
        result, guidance = self.read(module, session)
        self.assertEqual(result, {"error": runtime["UNKNOWN"]})
        for private in (
            "private-canary",
            "private.sqlite3",
            str(self.path),
            "Traceback",
        ):
            self.assertNotIn(private, guidance)
        return module._tasks, guidance

    def test_linked_read_and_explicit_migration_on_copy(self):
        before = Path("private.sqlite3").read_bytes()
        _, guidance = self.failure(SOURCE + LINK)
        self.assertEqual(guidance.count("collection.plan_migration()"), 1)
        self.assertEqual(before, Path("private.sqlite3").read_bytes())
        self.db.backup("trial.sqlite3", verify=(self.old,))
        sample = SOURCE.replace("private.sqlite3", "trial.sqlite3") + LINK
        module, session = self.open(sample)
        plan = module._tasks.plan_migration()
        self.assertEqual((plan.fields, plan.records), (("minutes",), 1))
        self.assertEqual(module._tasks.migrate(backup="before.sqlite3"), plan)
        self.assertEqual(
            hug.store.sqlite("before.sqlite3").verify(self.old), {"tasks": 1}
        )
        self.assertEqual(
            self.read(module, session), ({"rows": [["private-canary", "0"]]}, "")
        )
        self.assertEqual(before, Path("private.sqlite3").read_bytes())

    def test_authored_table_async_read(self):
        _, guidance = self.failure(
            SOURCE.replace("def recent", "async def recent") + PAGE
        )
        self.assertIn("Collection schema changed.", guidance)
        self.assertIn("plan_migration()", guidance)

    def test_incomplete_store_does_not_suggest_a_migration(self):
        with closing(sqlite3.connect("private.sqlite3")) as db, db:
            db.execute("DROP TABLE hug_collections")
        _, guidance = self.failure(SOURCE + LINK)
        self.assertIn("incomplete", guidance)
        self.assertNotIn("migration", guidance)

    def test_project_errors_cannot_impersonate_store_diagnostics(self):
        for error in (
            "ValueError(hug.store._SCHEMA_ERROR)",
            "ValueError(hug.store._INCOMPLETE)",
            'ValueError("private-canary")',
            "ValueError(Hostile())",
        ):
            for mode in (LINK, PAGE):
                with self.subTest(error=error, mode=mode):
                    source = SOURCE.replace(
                        "return list(_tasks.recent().items)", f"raise {error}"
                    )
                    _, guidance = self.failure(
                        source
                        + """
class Hostile:
    def __str__(self):
        open("formatted", "w").close()
        raise AssertionError
"""
                        + mode
                    )
                    self.assertEqual(guidance, "")
                    self.assertFalse(Path("formatted").exists())


if __name__ == "__main__":
    unittest.main()

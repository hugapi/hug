"""Exercise writes through ordinary collections on disposable databases."""

import asyncio
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

import hug


@dataclass
class Project:
    name: str


def bind(db):
    projects = db.collection("projects", Project)

    @dataclass
    class Job:
        project: Annotated[int, hug.Reference(projects, label="name")]
        task: str

    return projects, db.collection("jobs", Job), Job


class Transactions(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.folder / "work.sqlite3"

    def test_links_see_own_writes_and_failed_job_rolls_back_both(self):
        for db in [hug.store.memory(), hug.store.sqlite(self.path)]:
            with self.subTest(memory=db._path is None):
                projects, jobs, Job = bind(db)
                with self.assertRaisesRegex(ValueError, "abort"), db.transaction():
                    project = projects.add(Project("Lamp"), operation="project")
                    jobs.add(Job(project, "Wire"), operation="job")
                    self.assertEqual(jobs.count(), 1)
                    raise ValueError("abort")
                self.assertEqual((projects.count(), jobs.count()), (0, 0))
                with db.transaction():
                    project = projects.add(Project("Chair"), operation="project")
                    job = jobs.add(Job(project, "Paint"), operation="job")
                self.assertEqual(jobs.get(job).record.project, project)
                with self.assertRaises(hug.store.Conflict), db.transaction():
                    jobs.update(job, 1, task="Sand")
                    projects.update(project, 2, name="Stale")
                self.assertEqual(jobs.get(job).revision, 1)
                self.assertEqual(jobs.get(job).record.task, "Paint")

    def test_concurrent_observer_never_sees_half_a_change(self):
        db = hug.store.sqlite(self.path)
        projects, jobs, Job = bind(db)
        projects.add(Project("Earlier"))

        def counts():
            p, j, _ = bind(hug.store.sqlite(self.path))
            return p.count(), j.count()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with db.transaction():
                project = projects.add(Project("Shelf"))
                self.assertEqual(pool.submit(counts).result(timeout=5), (1, 0))
                jobs.add(Job(project, "Fit"))
                self.assertEqual(pool.submit(counts).result(timeout=5), (1, 0))
            self.assertEqual(pool.submit(counts).result(timeout=5), (2, 1))

    def test_caught_transition_refusal_restores_only_that_operation(self):
        def check(old, new):
            if new.name == "reject":
                raise ValueError("reject")
            if new.name == "reenter":
                projects.add(Project("hidden"))

        db = hug.store.memory()
        projects = db.collection("projects", Project, check_update=check)
        with db.transaction():
            item = projects.add(Project("Allowed"))
            with self.assertRaisesRegex(ValueError, "reject"):
                projects.update(item, 1, name="reject")
            with self.assertRaisesRegex(RuntimeError, "transition"):
                projects.update(item, 1, name="reenter")
            self.assertEqual(projects.get(item).revision, 1)
            projects.update(item, 1, name="Approved")
        self.assertEqual(projects.count(), 1)
        self.assertEqual(projects.get(item).record.name, "Approved")

    def test_no_nested_transactions_cross_store_access_or_external_copies(self):
        db = hug.store.sqlite(self.path)
        projects, _, _ = bind(db)
        path = self.folder / "copy"
        with db.transaction():
            projects.add(Project("Frame"))
            with self.assertRaises(RuntimeError), db.transaction():
                self.fail()
            with self.assertRaises(RuntimeError):
                bind(hug.store.memory())[0].count()
            with self.assertRaises(RuntimeError):
                db.backup(path)
            with self.assertRaises(RuntimeError):
                projects.export_json(path, columns=["name"])
            with self.assertRaises(RuntimeError):
                projects.migrate(backup=path)
        self.assertFalse(path.exists())

    def test_copied_context_does_not_reuse_another_task_or_closed_transaction(self):
        async def run():
            db = hug.store.memory()
            p, _, _ = bind(db)

            async def other():
                return p.count()

            with db.transaction():
                saved = copy_context()
                with self.assertRaisesRegex(RuntimeError, "task"):
                    await asyncio.create_task(other())
            with self.assertRaisesRegex(RuntimeError, "task"):
                saved.run(p.count)

        asyncio.run(run())

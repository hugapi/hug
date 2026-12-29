"""Progress is scoped to one visible job and one attempt."""

import tempfile
import unittest
from pathlib import Path

from hug_tasks import Controls, Queue, task

import hug


class Activity(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.queue = Queue(root / "jobs.sqlite3")

    def test_rounding_does_not_report_premature_completion(self):
        from hug_tasks.control import format_progress

        for fraction, text in ((None, "—"), (0, "0%"), (0.996, "99%"), (1, "100%")):
            self.assertEqual(format_progress(fraction), text)

    def test_retry_never_reuses_progress(self):
        attempts = []

        @task(repeatable=True)
        def fetch():
            attempts.append(self.queue.activity()[0])
            if len(attempts) == 1:
                hug.progress(0.75, "private")
                raise ValueError("try again")
            hug.progress(0.5)
            hug.progress(0.25)
            return 42

        job = self.queue.submit(fetch)
        self.queue.run_one()
        self.assertEqual(self.queue.activity()[0]["fraction"], 0.75)
        self.queue.retry(job.id)
        self.assertIsNone(self.queue.activity()[0]["fraction"])
        self.queue.run_one()
        self.assertEqual([a["fraction"] for a in attempts], [None, None])
        self.assertEqual([a["attempt"] for a in attempts], [1, 2])
        self.assertEqual(
            self.queue.activity(),
            [
                {
                    "id": job.id,
                    "name": "fetch",
                    "state": "done",
                    "attempt": 2,
                    "fraction": 0.25,
                }
            ],
        )
        self.assertEqual(job.result(), 42)

    def test_cancelling_a_queued_retry_keeps_old_progress_in_history_only(self):
        @task(repeatable=True)
        def fetch():
            hug.progress(0.5)
            raise ValueError()

        job = self.queue.submit(fetch)
        self.queue.run_one()
        self.queue.retry(job.id)
        job.cancel()
        self.assertIsNone(self.queue.activity()[0]["fraction"])
        self.assertIn(0.5, [event["fraction"] for event in job.progress()])

    def test_read_requires_all_three_permissions_every_time(self):
        @task()
        def fetch():
            hug.progress(0, "private")
            return "private"

        job = self.queue.submit(fetch)
        hidden = self.queue.submit(fetch)
        self.queue.drain()
        rights = {"list", "inspect", "events"}
        controls = Controls(
            self.queue,
            authorize=lambda actor, action, key: (
                actor == "reader" and key == job.id and action in rights
            ),
        )
        self.assertEqual(controls.activity("guest"), [])
        rows = controls.activity("reader")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["fraction"], 0)
        self.assertNotIn(hidden.id, str(rows))
        self.assertNotIn("private", str(rows))
        for action in tuple(rights):
            rights.remove(action)
            self.assertEqual(controls.activity("reader"), [])
            rights.add(action)

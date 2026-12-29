"""Cancellation is sticky across the public signature plan."""

import tempfile
import time
import unittest
from dataclasses import dataclass
from pathlib import Path

from hug_tasks import Queue

import hug


@dataclass
class Article:
    id: int


class ComposedJobs(unittest.TestCase):
    def exercise(self, stop, asynchronous):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        queue = Queue(root / "store")
        seen = []

        def load(number: int) -> Article:
            seen.append("first")
            if stop == "cancel":
                job.cancel()
            elif stop == "timeout":
                time.sleep(0.3)
            else:
                with queue.transaction() as db:
                    db.execute("update jobs set expires=0 where id=?", (job.id,))
            return Article(number)

        async def load_async(number: int) -> Article:
            return load(number)

        def other(edition: int) -> Article:
            seen.append("second")
            return Article(edition)

        @hug.task(timeout=0.15 if stop == "timeout" else None)
        @hug.inject(article=load_async if asynchronous else load, issue=other)
        def publish(article: Article, issue: Article) -> int:
            seen.append("handler")
            return article.id + issue.id

        @hug.task()
        def following() -> int:
            return 42

        job = queue.submit(publish, number=4, edition=2)
        independent = queue.submit(following)
        queue.drain()
        self.assertEqual(independent.result(1), 42)
        self.assertEqual(seen, ["first"])
        self.assertEqual(
            job.status(),
            {"cancel": "cancelled", "timeout": "failed", "lease": "uncertain"}[stop],
        )

    def test_stop_between_steps(self):
        for stop in ("cancel", "timeout", "lease"):
            for asynchronous in (False, True):
                with self.subTest(stop=stop, asynchronous=asynchronous):
                    self.exercise(stop, asynchronous)

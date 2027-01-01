"""A wall-clock rule belongs to its private queue, not just the task name."""

import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from hug_tasks import Queue, cron, depends, every, task
from hug_tasks.schedule import inspect_timer, replace_timer, tick

START = datetime(2026, 1, 1, 0, 59, tzinfo=UTC)
DUE = START + timedelta(minutes=1)


def scheduled(rule):
    @rule
    @task(name="publish")
    def publish():
        return 42

    return publish


class Recurrence(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "queue.db"

    def worker(self, fn):
        queue = Queue(self.path)
        queue.register(fn)
        return queue

    def test_zone_change_never_dispatches_at_previous_hour(self):
        old = self.worker(scheduled(cron("0 1 * * *", zone="UTC")))
        tick(old, START)
        updated = scheduled(cron("0 1 * * *", zone="America/New_York"))
        worker = self.worker(updated)
        before = inspect_timer(worker, "publish")
        self.assertEqual(before.rule, "cron 0 1 * * * UTC")
        for now in (START, DUE):
            with self.assertRaisesRegex(ValueError, "inspect_timer"):
                tick(worker, now)
        self.assertFalse(worker.list())
        self.assertEqual(inspect_timer(worker, "publish"), before)
        revised = replace_timer(worker, before, updated, after=DUE)
        self.assertEqual(revised.due, DUE.replace(hour=6).timestamp())
        self.assertEqual(revised.rule, "cron 0 1 * * * America/New_York")
        with self.assertRaisesRegex(ValueError, "changed"):
            replace_timer(worker, before, updated, after=DUE)
        with self.assertRaisesRegex(ValueError, "differs"):
            tick(old, DUE.replace(hour=6))
        self.assertFalse(worker.list())
        tick(worker, DUE.replace(hour=6))
        worker.drain()
        self.assertEqual([job["state"] for job in worker.list()], ["done"])

    def test_old_claimants_leave_new_graph_for_current_workers(self):
        calls = []

        def graph(seconds):
            @task()
            def prepare():
                calls.append(("prepare", seconds))

            @every(seconds)
            @depends(prepare)
            @task()
            def publish():
                calls.append(("publish", seconds))

            return publish, prepare

        original, old_parent = graph(60)
        revised, _ = graph(120)
        stale = self.worker(original)
        partial = self.worker(old_parent)
        tick(stale, START)
        current = self.worker(revised)
        replace_timer(current, inspect_timer(current, "publish"), revised, after=START)
        tick(current, DUE)
        jobs = current.list()
        self.assertEqual([job["name"] for job in jobs], ["prepare", "publish"])
        self.assertFalse(partial.run_one({jobs[0]["id"]}))
        stale.drain()
        self.assertEqual(calls, [])
        self.assertEqual(current.list(), jobs)
        self.assertTrue(current.run_one())
        self.assertFalse(stale.run_one({jobs[1]["id"]}))
        current.drain()
        self.assertEqual(calls, [("prepare", 120), ("publish", 120)])
        self.assertEqual([job["attempt"] for job in current.list()], [1, 1])

    def test_old_update_rolls_back_graph_and_timer(self):
        worker = self.worker(scheduled(every(60)))
        tick(worker, START)
        before = inspect_timer(worker, "publish")
        with (
            self.assertRaisesRegex(sqlite3.IntegrityError, "Upgrade"),
            worker.transaction() as db,
        ):
            db.execute(
                "insert into jobs(id,name,state) values('stale','publish','queued')"
            )
            db.execute(
                "update timers set due=? where name=?", (DUE.timestamp(), "publish")
            )
        self.assertEqual(inspect_timer(worker, "publish"), before)
        self.assertFalse(worker.list())
        # Even re-arming to the same time invalidates the previous review.
        fn = worker.functions["publish"]
        replace_timer(worker, before, fn, after=START)
        with self.assertRaisesRegex(ValueError, "changed"):
            replace_timer(worker, before, fn, after=START)

    def test_changed_rule_stops_whole_poll(self):
        @every(60)
        @task()
        def first():
            pass

        for seconds in (60, 120):
            worker = self.worker(first)
            worker.register(scheduled(every(seconds)))
            if seconds == 60:
                tick(worker, START)
            else:
                with self.assertRaisesRegex(ValueError, "differs"):
                    tick(worker, DUE)
        self.assertEqual(inspect_timer(worker, "first").due, DUE.timestamp())
        self.assertFalse(worker.list())

    def test_legacy_upgrade_requires_review(self):
        with sqlite3.connect(self.path) as db:
            db.execute("create table timers(name text primary key, due real)")
            db.execute("insert into timers values('publish', ?)", (DUE.timestamp(),))
        db.close()
        fn = scheduled(every(60))
        queue = self.worker(fn)
        with self.assertRaisesRegex(ValueError, "missing"):
            tick(queue, DUE)
        before = inspect_timer(queue, "publish")
        self.assertIsNone(before.rule)
        self.assertEqual(before.due, DUE.timestamp())
        self.assertFalse(queue.list())
        replace_timer(queue, before, fn, after=DUE)
        restarted = self.worker(scheduled(every(60.0)))
        tick(restarted, DUE)
        self.assertFalse(restarted.list())
        tick(restarted, DUE + timedelta(minutes=1))
        self.assertEqual(len(restarted.list()), 1)

    def test_operators_cannot_overwrite_another_choice(self):
        workers = [self.worker(scheduled(every(60))) for _ in range(2)]
        tick(workers[0], START)
        barrier = Barrier(2, timeout=5)

        def choose(pair):
            worker, seconds = pair
            snapshot = inspect_timer(worker, "publish")
            barrier.wait()
            try:
                return replace_timer(
                    worker, snapshot, scheduled(every(seconds)), after=START
                )
            except ValueError as error:
                self.assertIn("changed", str(error))
                return None

        with ThreadPoolExecutor(2) as pool:
            winners = list(
                filter(None, pool.map(choose, zip(workers, [90, 120], strict=True)))
            )
        self.assertEqual(len(winners), 1)
        self.assertEqual(inspect_timer(workers[0], "publish").rule, winners[0].rule)

    def test_replacement_during_poll(self):
        fn = scheduled(every(60))
        worker = self.worker(fn)
        tick(worker, START)
        other = self.worker(scheduled(every(120)))
        before = inspect_timer(other, "publish")
        original = fn.__queue_next__

        def changed(now):
            replace_timer(other, before, other.functions["publish"], after=now)
            return original(now)

        with (
            patch.object(fn, "__queue_next__", changed),
            self.assertRaisesRegex(ValueError, "differs"),
        ):
            tick(worker, DUE)
        self.assertFalse(worker.list())
        self.assertEqual(inspect_timer(other, "publish").rule, "every 120000000us")

    def test_active_or_foreign_timer(self):
        fn = scheduled(every(60))
        with self.assertRaisesRegex(ValueError, "one recurrence"):
            cron("0 1 * * *", zone="UTC")(fn)
        north = Queue.provision(self.path, principal="north")
        south = Queue.provision(self.root / "other", principal="south")
        for queue in (north, south):
            queue.register(fn)
            tick(queue, START)
        snapshot = inspect_timer(north, "publish")
        with self.assertRaisesRegex(ValueError, "this queue"):
            replace_timer(south, snapshot, fn, after=DUE)
        with self.assertRaisesRegex(ValueError, "matching"):
            replace_timer(north, snapshot, fn.__queue_next__, after=DUE)
        job = north.submit(fn)
        with self.assertRaisesRegex(ValueError, "active"):
            replace_timer(north, snapshot, fn, after=DUE)
        north.claim()
        with north.transaction() as db:
            db.execute("update jobs set expires=0 where id=?", (job.id,))
        north.claim()
        self.assertEqual(job.status(), "uncertain")
        with self.assertRaisesRegex(ValueError, "uncertain"):
            replace_timer(north, snapshot, fn, after=DUE)
        self.assertEqual(inspect_timer(north, "publish"), snapshot)

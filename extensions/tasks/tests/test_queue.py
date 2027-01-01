import tempfile
import time
import unittest
from concurrent.futures import CancelledError
from datetime import UTC, datetime
from pathlib import Path

import hug_tasks
from hug_tasks import Queue, checkpoint
from hug_tasks.schedule import tick

import hug


class Jobs(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.q = Queue(self.root / "queue.db")

    def test_competing_clocks_on_one_private_database(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        calls = []

        @hug.every(60)
        @hug.task()
        def refresh():
            calls.append(1)

        workers = [Queue(self.q.path) for _ in range(4)]
        for worker in workers:
            worker.register(refresh)
        barrier = Barrier(len(workers), timeout=10)

        def poll(worker, minute):
            barrier.wait()
            tick(worker, datetime(2026, 1, 1, 0, minute, tzinfo=UTC))

        with ThreadPoolExecutor(len(workers)) as pool:
            for minute, expected in [(0, 0), (5, 1), (6, 1), (7, 2)]:
                results = [pool.submit(poll, w, minute) for w in workers]
                for result in results:
                    result.result(timeout=15)
                self.assertEqual(len(self.q.list()), expected)
                if minute in (6, 7):
                    list(pool.map(lambda worker: worker.drain(), workers))
                    self.assertEqual(len(calls), expected)

    def test_cancel_before_pulling_another_partition(self):
        reads = []

        def partitions():
            for index in range(2):
                reads.append(index)
                yield index

        @hug.task(repeatable=True, retries=2)
        def refresh():
            for part in hug.progress(partitions()):
                if part == 0:
                    future.cancel()

        future = self.q.submit(refresh)
        self.q.drain()
        self.assertEqual(future.status(), "cancelled")
        self.assertEqual(reads, [0])
        self.assertEqual(
            [event["kind"] for event in future.progress()],
            ["queued", "running", "cancel_requested", "cancelled"],
        )

    def test_stack(self):
        self.assertIs(hug.task, hug_tasks.task)

        @hug.task(name="multiply")
        @hug.cli()
        def double(n: int) -> int:
            hug.progress(0.5, "secret")
            return n * 2

        self.assertEqual(double(3), 6)
        first = self.q.submit(double, "3", idempotency_key="a")
        self.assertEqual(first.id, self.q.submit(double, "3", idempotency_key="a").id)
        with self.assertRaises(ValueError):
            self.q.submit(double, 5, idempotency_key="a")
        final = self.q.submit(double, first)
        self.q.drain(2)
        self.assertEqual(final.result(1), 12)
        self.assertNotIn("secret", str(first.progress()))
        self.assertEqual(first.progress()[2]["fraction"], 0.5)
        with self.assertRaises(ValueError):
            Queue(self.root / "other").submit(double, first)

    def test_retry(self):
        @hug.task(repeatable=True, retries=1, backoff=0)
        def resume() -> int:
            if not checkpoint():
                checkpoint(7)
                raise RuntimeError()
            return checkpoint()

        future = self.q.submit(resume)
        self.q.drain()
        self.assertEqual(future.result(1), 7)
        self.assertEqual(self.q.get(future.id)["attempt"], 2)

    def test_cancel_and_lease(self):
        @hug.task()
        def once():
            raise AssertionError()

        future = self.q.submit(once)
        self.assertTrue(future.cancel())
        with self.assertRaises(CancelledError):
            future.result(0)
        active = self.q.submit(once)
        row, *_ = self.q.claim()
        self.q.update(row, expires=0)
        self.q.drain()
        self.assertEqual(active.status(), "uncertain")
        with self.assertRaises(CancelledError):
            self.q.update(row, state="done")
        with self.assertRaises(ValueError):
            self.q.retry(active.id)

    def test_no_duplicate_write(self):
        calls = []

        @hug.effect(kind="write")
        def save(number: int) -> int: ...
        @hug.task(repeatable=True, retries=2, backoff=0)
        @hug.effects(save)
        def publish():
            save(1)
            raise RuntimeError("lost acknowledgment")

        future = self.q.submit(publish)
        with hug.handle({save: lambda number: calls.append(number) or number}):
            self.q.drain()
        self.assertEqual(calls, [1])
        self.assertEqual(future.status(), "uncertain")
        with self.assertRaises(ValueError):
            self.q.retry(future.id)

    def test_timeout(self):
        @hug.task(timeout=0.01)
        def slow():
            time.sleep(0.03)
            hug.progress(1)

        future = self.q.submit(slow)
        self.q.drain()
        self.assertEqual(future.status(), "failed")

    def test_invalid_workflow_never_queues_a_prerequisite(self):
        calls = []

        @hug.task()
        def prepare():
            calls.append("prepare")

        @hug.workflow()
        @hug.depends(prepare)
        def publish(*, count: int):
            calls.append(count)

        @hug.task()
        @hug.depends(prepare)
        def requires_input(dataset: str):
            calls.append(dataset)

        @hug.workflow()
        @hug.depends(requires_input)
        def finish():
            calls.append("finish")

        for fn, args in [(publish, ()), (publish, (1,)), (finish, ())]:
            with self.subTest(fn=fn, args=args):
                with self.assertRaisesRegex(ValueError, "Invalid arguments"):
                    self.q.submit(fn, *args)
                self.q.drain()
                self.assertEqual(self.q.list(), [])
                self.assertEqual(calls, [])
        valid = self.q.submit(publish, count="42")
        self.q.drain()
        self.assertEqual(valid.status(), "done")
        self.assertEqual(calls, ["prepare", 42])

    def test_cycle(self):
        @hug.task()
        def read():
            pass

        @hug.workflow()
        @hug.depends(read)
        def write():
            pass

        hug.depends(write)(read)
        with self.assertRaises(ValueError):
            self.q.submit(write)
        self.assertFalse(self.q.list())

    def test_calendar(self):
        def due(expression, after, zone="UTC"):
            return hug.cron(expression, zone=zone)(lambda: None).__queue_next__(after)

        start = datetime(2096, 2, 29, tzinfo=UTC)
        self.assertEqual(due("0 0 29 2 *", start), datetime(2104, 2, 29, tzinfo=UTC))
        self.assertEqual(
            due("*/15 9-17/2 * * 1-5", datetime(2026, 3, 6, 17, 45, tzinfo=UTC)),
            datetime(2026, 3, 9, 9, tzinfo=UTC),
        )
        self.assertEqual(
            due("30 2 * * *", datetime(2026, 3, 8, 6, tzinfo=UTC), "America/New_York"),
            datetime(2026, 3, 9, 6, 30, tzinfo=UTC),
        )
        for invalid in ("*/0", "1-0", "5/2", "0-60", "*/", "-1"):
            with self.assertRaises(ValueError):
                hug.cron(f"{invalid} * * * *", zone="UTC")

    def test_clock(self):
        @hug.cron("30 1 * * *", zone="America/New_York")
        @hug.task()
        def update():
            pass

        self.q.register(update)
        tick(self.q, datetime(2026, 11, 1, 5, 29, tzinfo=UTC))
        tick(self.q, datetime(2026, 11, 1, 5, 30, tzinfo=UTC))
        self.q.drain()
        tick(self.q, datetime(2026, 11, 1, 6, 30, tzinfo=UTC))
        self.assertEqual(len(self.q.list()), 1)

    def test_outbox(self):
        @hug.task()
        def stage(success: bool):
            hug_tasks.defer("once", {"name": "hidden"})
            if not success:
                raise ValueError("abort")

        self.q.submit(stage, False)
        self.q.drain()
        box = self.q.outbox
        self.assertFalse(box.list())
        future = self.q.submit(stage, True)
        self.q.drain()
        self.assertEqual(future.status(), "done")
        self.assertNotIn("hidden", str(box.list()))
        attempts = []

        def delivery(key, payload):
            attempts.append(key)
            raise TimeoutError()

        with self.assertRaises(TimeoutError):
            box.deliver("once", delivery)
        with self.assertRaises(ValueError):
            box.deliver("once", delivery)
        box.confirm("once", "verified-receipt")
        self.assertEqual(box.list()[0]["state"], "delivered")
        self.assertEqual(attempts, ["once"])

    def test_deny_blocks_children_without_treating_results_as_errors(self):
        calls = []

        @hug.task()
        @hug.managed(requires=lambda: "private denial")
        def denied():
            calls.append(1)

        @hug.task()
        def publish(value: str):
            calls.append(value)

        @hug.task()
        def stats():
            return {"errors": 0}

        parent = self.q.submit(denied)
        child = self.q.submit(publish, parent)
        result = self.q.submit(stats)
        self.q.drain()
        self.assertEqual((parent.status(), child.status()), ("failed", "blocked"))
        self.assertEqual(result.result(1), {"errors": 0})
        self.assertFalse(calls)

    def test_reconcile_and_recover_schedule(self):
        @hug.every(60)
        @hug.task()
        def hourly():
            pass

        self.q.register(hourly)
        tick(self.q, datetime(2026, 1, 1, tzinfo=UTC))
        tick(self.q, datetime(2026, 1, 1, 0, 1, tzinfo=UTC))
        row, *_ = self.q.claim()
        self.q.update(row, expires=0)
        self.q.drain()
        tick(self.q, datetime(2026, 1, 1, 0, 2, tzinfo=UTC))
        self.assertEqual(len(self.q.list()), 1)
        self.q.reconcile(row["id"], receipt="confirmed externally")
        tick(self.q, datetime(2026, 1, 1, 0, 3, tzinfo=UTC))
        self.assertEqual(len(self.q.list()), 2)
        with self.assertRaises(ValueError):
            hug.cron("0 0 30 2 *", zone="UTC")

    def test_no_handler_is_no_dispatch(self):
        @hug.effect(kind="write")
        def save(value: int) -> int: ...
        @hug.task()
        def attempt():
            return save(2)

        future = self.q.submit(attempt)
        self.q.drain()
        self.assertEqual(future.status(), "failed")

    def test_changed_policy_and_actor(self):
        @hug.task()
        def action():
            pass

        @hug.task(name="action", timeout=1)
        def changed():
            pass

        future = self.q.submit(action, idempotency_key="key")
        other = Queue(self.q.path, actor="other")
        self.assertNotEqual(other.submit(action, idempotency_key="key").id, future.id)
        worker = Queue(self.q.path)
        worker.register(changed)
        worker.drain()
        self.assertEqual(future.status(), "incompatible")

    def test_imported_dependency(self):
        @hug.task()
        def leaf():
            pass

        @hug.workflow()
        @hug.depends(leaf)
        def flow():
            pass

        future = self.q.submit(flow)
        worker = Queue(self.q.path)
        worker.register(flow)
        worker.drain()
        self.assertEqual(future.status(), "done")

    def test_transient_heartbeat_lock(self):
        import sqlite3
        from threading import Event
        from unittest.mock import patch

        renewed = Event()
        self.q.lease = 6

        @hug.task()
        def slow():
            if not renewed.wait(10):
                raise TimeoutError("Heartbeat did not recover")
            return 1

        write = self.q.update
        failed = []

        def flaky(row, **changes):
            if "expires" in changes and not failed:
                failed.append(True)
                raise sqlite3.OperationalError("database is locked")
            result = write(row, **changes)
            if "expires" in changes:
                renewed.set()
            return result

        future = self.q.submit(slow)
        with patch.object(self.q, "update", flaky):
            self.q.drain()
        self.assertTrue(failed)
        self.assertEqual(future.result(1), 1)

    def test_uncertain_parent_holds_entire_schedule(self):
        calls = []

        @hug.effect(kind="write")
        def send(n: int) -> int: ...
        def lost(n):
            calls.append(n)
            raise TimeoutError()

        @hug.task()
        def parent():
            send(1)

        @hug.task()
        @hug.depends(parent)
        def middle():
            pass

        @hug.every(60)
        @hug.workflow()
        @hug.depends(middle)
        def scheduled():
            pass

        self.q.register(scheduled)
        with hug.handle({send: lost}):
            for minute in range(5):
                tick(self.q, datetime(2026, 1, 1, 0, minute, tzinfo=UTC))
                self.q.drain()
        self.assertEqual(calls, [1])
        self.assertEqual(
            [j["state"] for j in self.q.list()], ["uncertain", "blocked", "blocked"]
        )

    def test_wrapped_local_denial(self):
        calls = []

        @hug.effect(kind="read")
        def read() -> int: ...
        @hug.task()
        @hug.effects(read)
        @hug.managed(requires=lambda: "denied")
        def denied():
            calls.append("body")

        @hug.task()
        def child(value: str):
            calls.append(value)

        parent = self.q.submit(denied)
        result = self.q.submit(child, parent)
        self.q.drain()
        self.assertEqual((parent.status(), result.status()), ("failed", "blocked"))
        self.assertEqual(calls, [])
        self.assertEqual(denied(), "denied")

    def test_child_lease_is_independent(self):
        from contextlib import chdir
        from threading import Event

        finished = Event()
        children = []

        @hug.effect(kind="write")
        def save(value: int) -> int: ...
        @hug.task()
        def inner():
            if not finished.wait(5):
                raise TimeoutError()
            return save(7)

        @hug.task()
        def outer():
            children.append(hug_tasks.submit(inner))

        with chdir(self.root), hug.handle({save: lambda value: value}):
            parent = hug_tasks.submit(outer)
            parent.result(5)
            finished.set()
            self.assertEqual(children[0].result(5), 7)
            self.assertFalse(parent.queue.get(parent.id)["dirty"])

    def test_authorized_resume(self):
        @hug.task(repeatable=True)
        def load():
            if not checkpoint():
                checkpoint(True)
                raise ValueError("private")
            return 42

        @hug.task()
        def save(value: int):
            return value

        parent = self.q.submit(load)
        child = self.q.submit(save, parent)
        discarded = self.q.submit(save, parent)
        self.q.drain()
        view = hug_tasks.Controls(
            self.q,
            authorize=lambda actor, action, key: (
                actor == "owner"
                or (
                    actor == "child"
                    and key == child.id
                    and action in {"list", "inspect", "dependencies"}
                )
            ),
        )
        self.assertEqual([j["id"] for j in view.list("child")], [child.id])
        self.assertEqual(view.request("child", "dependencies", child.id), [])
        self.assertEqual(
            view.request("owner", "dependencies", child.id)[0]["state"], "failed"
        )
        with self.assertRaises(PermissionError):
            view.request("child", "resume", child.id)
        with self.assertRaises(ValueError):
            view.request("owner", "resume", child.id)
        self.assertTrue(discarded.cancel())
        view.request("owner", "retry", parent.id)
        self.q.drain()
        self.assertEqual(child.status(), "blocked")
        view.request("owner", "resume", child.id)
        for future in (discarded, child):
            with self.assertRaises(ValueError):
                self.q.resume(future.id)
        self.q.drain()
        self.assertEqual(child.result(1), 42)
        self.assertEqual(discarded.status(), "cancelled")
        self.assertEqual(
            [e["kind"] for e in child.progress()],
            ["queued", "blocked", "resumed", "running", "done"],
        )
        self.assertNotIn("private", str(view.request("owner", "events", parent.id)))

    def test_targeted_claim_does_not_recover_another_lease(self):
        @hug.task()
        def work():
            return 42

        abandoned = self.q.submit(work)
        row, *_ = self.q.claim()
        self.q.update(row, expires=0)
        target = self.q.submit(work)
        view = hug_tasks.Controls(
            self.q,
            authorize=lambda actor, action, key: (
                actor == "operator" and action == "run" and key == target.id
            ),
        )
        with self.assertRaises(PermissionError):
            view.run("operator", abandoned.id)
        self.assertTrue(view.run("operator", target.id))
        self.assertEqual(target.result(1), 42)
        self.assertEqual(abandoned.status(), "running")
        self.q.drain()
        self.assertEqual(abandoned.status(), "uncertain")

    def test_nested_write_fences_retries_and_ticks(self):
        calls = []

        @hug.effect(kind="write")
        def send(n: int) -> int: ...
        def lost(n):
            calls.append(n)
            raise TimeoutError()

        @hug.task()
        def inner():
            send(1)

        @hug.every(60)
        @hug.task(repeatable=True, retries=2, backoff=0)
        def outer():
            child = self.q.submit(inner)
            self.q.run_one(child.jobs)
            child.result(1)

        self.q.register(outer)
        with hug.handle({send: lost}):
            for minute in range(5):
                tick(self.q, datetime(2026, 1, 1, 0, minute, tzinfo=UTC))
                self.q.drain()
        self.assertEqual(calls, [1])
        parent, child = self.q.list()
        self.assertEqual([parent["state"], child["state"]], ["uncertain", "uncertain"])
        with self.assertRaises(ValueError):
            self.q.retry(parent["id"])
        self.q.reconcile(parent["id"], receipt="reviewed submission")
        tick(self.q, datetime(2026, 1, 1, 0, 5, tzinfo=UTC))
        self.assertEqual(len(self.q.list()), 2)

    def test_all_local_workflows_can_wait_for_nested_futures(self):
        from contextlib import chdir
        from threading import Barrier

        gate = Barrier(4, timeout=6)

        @hug.task()
        def double(n: int):
            return n * 2

        @hug.workflow()
        def partition(n: int):
            return hug.submit(double, n).result(4)

        @hug.workflow()
        def batch(n: int):
            gate.wait()
            return hug.submit(partition, n).result(6)

        with chdir(self.root):
            jobs = [hug.submit(batch, n) for n in range(4)]
            self.assertEqual([job.result(10) for job in jobs], [0, 2, 4, 6])
            rows = jobs[0].queue.list()
            self.assertEqual(len(rows), 12)
            self.assertTrue(all(row["attempt"] == 1 for row in rows))

    def test_deferred_continuations_yield_to_a_ready_helper(self):
        from contextlib import chdir

        continuations = []

        @hug.task()
        def after(value: int):
            return value + 1

        @hug.task()
        def helper():
            return 42

        @hug.workflow()
        def parent():
            current = hug.submit(parent, idempotency_key="original")
            continuations.extend(hug.submit(after, current) for _ in range(4))
            return hug.submit(helper).result(4)

        with chdir(self.root):
            original = hug.submit(parent, idempotency_key="original")
            self.assertEqual(original.result(6), 42)
            self.assertEqual([job.result(4) for job in continuations], [43] * 4)
            self.assertEqual(len(original.queue.list()), 6)

    def test_wait_through_alternate_path_detects_self(self):
        (self.root / "sub").mkdir()
        other = Queue(self.root / "sub" / ".." / "queue.db")

        @hug.task()
        def recursive():
            try:
                hug_tasks.Future(other, original.id).result(0.5)
            except ValueError as exc:
                return str(exc)

        original = self.q.submit(recursive)
        self.q.drain()
        self.assertEqual(original.result(0), "Cyclic task wait")

    def test_waits_reject_self_and_transitive_future_cycles(self):
        rejected = []
        children = []

        @hug.task()
        def forward(value: int):
            return value

        @hug.workflow()
        def root():
            same = self.q.submit(root, idempotency_key="root")
            first = self.q.submit(forward, original)
            last = self.q.submit(forward, value=first)
            children.extend((first, last))
            for future in (same, last):
                try:
                    future.result(0.5)
                except ValueError as exc:
                    rejected.append(str(exc))
            return 21

        original = self.q.submit(root, idempotency_key="root")
        self.q.drain()
        self.assertEqual(rejected, ["Cyclic task wait"] * 2)
        self.assertEqual([child.result(0) for child in children], [21, 21])

    def test_concurrent_wait_cycle_has_one_winner(self):
        from threading import Barrier

        gate = Barrier(2, timeout=5)

        @hug.task()
        def peer(index: int):
            gate.wait()
            try:
                return jobs[1 - index].result(3) + 1
            except ValueError as exc:
                if str(exc) != "Cyclic task wait":
                    raise
                return 0

        jobs = [self.q.submit(peer, index) for index in range(2)]
        self.q.drain(2)
        self.assertEqual(sorted(job.result(0) for job in jobs), [0, 1])
        with self.q.transaction(read=True) as db:
            self.assertEqual(db.execute("select count(*) from waits").fetchone()[0], 0)

    def test_cancel_workflow_wait_without_cancelling_child(self):
        from contextlib import chdir
        from threading import Event

        started, release, stopped = Event(), Event(), Event()
        children = []

        @hug.task()
        def child():
            started.set()
            if not release.wait(8):
                raise TimeoutError()
            return 42

        @hug.workflow()
        def batch():
            future = hug.submit(child)
            children.append(future)
            try:
                return future.result(6)
            finally:
                stopped.set()

        with chdir(self.root):
            parent = hug.submit(batch)
            try:
                self.assertTrue(started.wait(3))
                self.assertTrue(parent.cancel())
                self.assertTrue(stopped.wait(2))
                with self.assertRaisesRegex(RuntimeError, "uncertain"):
                    parent.result(2)
                self.assertEqual(children[0].status(), "running")
            finally:
                release.set()
                if children:
                    self.assertEqual(children[0].result(3), 42)

    def test_expired_wait_cannot_block_a_new_wait_before_recovery(self):
        @hug.task()
        def abandoned():
            raise AssertionError("The old worker is gone")

        @hug.task()
        def observer():
            try:
                old.result(0.05)
            except TimeoutError:
                return "pending recovery"

        old = self.q.submit(abandoned)
        current = self.q.submit(observer)
        row, *_ = self.q.claim({old.id})
        # Simulate an expired lease with a registered wait that no poller
        # has cleaned up. Following that stale edge would imply a cycle.
        with self.q.transaction() as db:
            db.execute(
                "insert into waits values(?,?,?,?)",
                ("stale", old.id, row["owner"], current.id),
            )
        self.q.update(row, expires=0)
        self.assertTrue(self.q.run_one({current.id}))
        self.assertEqual(current.result(0), "pending recovery")
        self.assertEqual(old.status(), "running")
        self.q.drain()
        self.assertEqual(old.status(), "uncertain")

    def test_pending_wait_stops_on_timeout_or_lease_loss(self):
        from concurrent.futures import ThreadPoolExecutor

        def exercise(stop):
            queue = Queue(self.root / stop)
            interrupted = []

            @hug.task()
            def child():
                return 42

            @hug.task(timeout=0.6 if stop == "timeout" else None)
            def waiting():
                try:
                    return pending.result(5)
                except CancelledError:
                    interrupted.append(stop)
                    raise

            pending = queue.submit(child)
            parent = queue.submit(waiting)
            with ThreadPoolExecutor(1) as worker:
                running = worker.submit(queue.run_one, {parent.id})
                if stop == "lease":
                    deadline = time.monotonic() + 3
                    while time.monotonic() < deadline:
                        with queue.transaction(read=True) as db:
                            if db.execute("select 1 from waits").fetchone():
                                break
                        time.sleep(0.02)
                    else:
                        self.fail("Missing pending wait")
                    queue.update(queue.get(parent.id), expires=0)
                self.assertTrue(running.result(3))
            self.assertEqual(interrupted, [stop])
            self.assertEqual(pending.status(), "queued")
            self.assertFalse(queue.run_one({parent.id}))
            self.assertEqual(
                parent.status(), "failed" if stop == "timeout" else "uncertain"
            )
            with queue.transaction(read=True) as db:
                self.assertFalse(db.execute("select 1 from waits").fetchone())

        exercise("timeout")
        exercise("lease")

    def test_local_drive_recovers_abandoned_future(self):
        from contextlib import chdir

        @hug.task()
        def parent():
            return 1

        @hug.task()
        def child(n: int):
            return n

        with chdir(self.root):
            queue = Queue()
            abandoned = queue.submit(parent)
            row, *_ = queue.claim()
            queue.update(row, expires=0)
            future = hug_tasks.submit(child, abandoned)
            try:
                with self.assertRaisesRegex(RuntimeError, "blocked"):
                    future.result(3)
                self.assertEqual(abandoned.status(), "uncertain")
            finally:
                future.cancel()

    def test_running_loop_preserves_unclaimed_job(self):
        import asyncio

        @hug.task()
        async def work():
            return 42

        job = self.q.submit(work)
        controls = hug_tasks.Controls(self.q, authorize=lambda *_: True)

        async def main():
            with self.assertRaisesRegex(RuntimeError, "to_thread"):
                controls.run("owner", job.id)
            self.assertEqual(job.status(), "queued")
            self.assertTrue(await asyncio.to_thread(controls.run, "owner", job.id))

        asyncio.run(main())
        self.assertEqual(job.result(1), 42)

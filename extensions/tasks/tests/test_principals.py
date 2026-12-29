"""Independent private stores behind a single local worker service."""

import json
import runpy
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from hug_tasks import Queue, defer, task
from hug_tasks.schedule import every, tick
from hug_tasks.sqs import Wakeups

import hug


class Principals(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "private #1" / "jobs.db"

    def test_never_adopt_or_replace(self):
        with self.assertRaises(sqlite3.OperationalError):
            Queue(self.path, principal="north")
        self.assertFalse(self.path.exists())
        legacy = Queue(self.path)
        with self.assertRaises(FileExistsError):
            Queue.provision(self.path, principal="north")
        with self.assertRaises(PermissionError):
            Queue(self.path, principal="north")
        self.assertEqual(legacy.list(), [])
        second = self.root / "second.db"
        bound = Queue.provision(second, principal="south")
        for principal in (None, "north"):
            with self.assertRaises(PermissionError):
                Queue(second, principal=principal)
        second.replace(self.path)
        with self.assertRaises(PermissionError):
            legacy.list()
        with self.assertRaises(sqlite3.OperationalError):
            bound.list()
        self.assertFalse(second.exists())
        self.assertEqual(Queue(self.path, principal="south").list(), [])

    def test_concurrent_cold_start(self):
        gate = threading.Barrier(8, timeout=10)

        def start(path):
            gate.wait()
            queue = Queue(path)
            with queue.transaction(read=True) as db:
                return db.execute("pragma journal_mode").fetchone()[0]

        with ThreadPoolExecutor(8) as pool:
            for index in range(6):
                store = self.root / str(index)
                self.assertEqual(list(pool.map(start, [store] * 8)), ["wal"] * 8)

    def test_journal_upgrade_retries_only_busy(self):
        connect = sqlite3.connect
        errors = [sqlite3.SQLITE_BUSY]

        class Contention(sqlite3.Connection):
            def execute(self, sql, *args):
                if sql.lower() == "pragma journal_mode=wal" and errors:
                    exc = sqlite3.OperationalError("injected journal error")
                    exc.sqlite_errorcode = errors.pop()
                    raise exc
                return super().execute(sql, *args)

        def open_store(*args, **kwargs):
            return connect(*args, **kwargs, factory=Contention)

        with patch("sqlite3.connect", open_store):
            queue = Queue(self.path)
            with queue.transaction(read=True) as db:
                self.assertEqual(db.execute("pragma journal_mode").fetchone()[0], "wal")
            errors.append(sqlite3.SQLITE_IOERR)
            with self.assertRaisesRegex(sqlite3.OperationalError, "injected"):
                Queue(self.path)

    def test_interrupted_provision(self):
        with (
            patch("sqlite3.connect", side_effect=sqlite3.OperationalError),
            self.assertRaises(sqlite3.OperationalError),
        ):
            Queue.provision(self.path, principal="north")
        self.assertFalse(self.path.exists())
        queue = Queue.provision(self.path, principal="north")
        self.assertEqual(queue.list(), [])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_principal_change_stops_heartbeat(self):
        from concurrent.futures import Future

        queue = Queue.provision(self.path, principal="north")
        queue.lease = 1.5
        other = Queue.provision(self.root / "other", principal="south")
        saved = self.root / "saved"
        heartbeat = Future()
        update = queue.update

        def renew(row, **changes):
            if "expires" not in changes:
                return update(row, **changes)
            self.path.rename(saved)
            other.path.rename(self.path)
            try:
                update(row, **changes)
            finally:
                self.path.rename(other.path)
                saved.rename(self.path)
                heartbeat.set_result(threading.current_thread())

        @task()
        def refresh():
            heartbeat.result(3).join(3)
            hug.progress(1)

        job = queue.submit(refresh)
        with (
            patch.object(queue, "update", renew),
            patch("threading.excepthook") as error,
        ):
            queue.run_one()
            error.assert_not_called()
        self.assertEqual(job.status(), "uncertain")
        self.assertFalse(queue.run_one())
        self.assertEqual(other.list(), [])

    def test_atomic_tick_after_interrupted_advance(self):
        @every(60)
        @task()
        def refresh():
            defer("receipt", 1)

        first = Queue.provision(self.path, principal="north")
        first.register(refresh)
        tick(first, datetime(2026, 1, 1, tzinfo=UTC))
        due = datetime(2026, 1, 1, 0, 1, tzinfo=UTC)
        with first.transaction() as db:
            db.execute("""create trigger fail before update on timers
                begin select raise(abort, 'injected failure'); end""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "injected failure"):
            tick(first, due)
        self.assertEqual(first.list(), [])
        with first.transaction() as db:
            db.execute("drop trigger fail")
        second = Queue(self.path, principal="north", actor="replacement")
        second.register(refresh)
        tick(second, due)
        second.drain()
        self.assertEqual(len(first.list()), 1)
        self.assertEqual(len(first.outbox.list()), 1)
        with self.assertRaisesRegex(ValueError, "timezone"):
            tick(second, due.replace(tzinfo=None))

    def test_legacy_committed_occurrence_after_actor_change(self):
        @every(60)
        @task()
        def refresh():
            return 42

        first = Queue(self.path, actor="old")
        first.register(refresh)
        tick(first, datetime(2026, 1, 1, tzinfo=UTC))
        due = datetime(2026, 1, 1, 0, 1, tzinfo=UTC)
        # Historical state after graph commit but before timer advancement.
        key = f"tick/refresh/{due.timestamp()}"
        with self.assertRaisesRegex(ValueError, "reserved"):
            first.submit(refresh, idempotency_key=key)
        job = first.submit(refresh)
        with first.transaction() as db:
            db.execute(
                "update jobs set dedup=? where id=?",
                (json.dumps(["old", key, "refresh", "refresh"]), job.id),
            )
        first.drain()
        replacement = Queue(self.path, actor="replacement")
        replacement.register(refresh)
        tick(replacement, due)
        self.assertEqual(len(replacement.list()), 1)
        self.assertEqual(replacement.schedule(job.id), due.timestamp() + 60)
        tick(replacement, datetime(2026, 1, 1, 0, 2, tzinfo=UTC))
        self.assertEqual(len(replacement.list()), 2)

    def test_schedule_and_outbox(self):
        @every(60)
        @task()
        def count():
            defer("same-key", 42)
            return 42

        a = Queue.provision(self.path, principal="north")
        b = Queue.provision(self.root / "other", principal="south")
        for queue in (a, b):
            queue.register(count)
            tick(queue, datetime(2026, 1, 1, tzinfo=UTC))
            tick(queue, datetime(2026, 1, 1, 0, 1, tzinfo=UTC))
            queue.drain()
            self.assertEqual(len(queue.list()), 1)
        a.outbox.deliver("same-key", lambda key, payload: "local receipt")
        self.assertEqual(b.outbox.list()[0]["state"], "pending")
        b.path.replace(a.path)
        with self.assertRaises(PermissionError):
            a.outbox.list()
        with self.assertRaises(PermissionError):
            tick(a, datetime(2026, 1, 1, 0, 2, tzinfo=UTC))
        with self.assertRaises(PermissionError):
            a.submit(count)

    def test_reject_foreign_dependencies_and_wakeups(self):
        @task()
        def fetch():
            return 1

        @task()
        def publish(rows):
            return rows

        a = Queue.provision(self.path, principal="north")
        b = Queue.provision(self.root / "other", principal="south")
        future = a.submit(fetch)
        with self.assertRaisesRegex(ValueError, "Foreign"):
            b.submit(publish, future)
        with self.assertRaisesRegex(ValueError, "this queue"):
            Wakeups(b, client=None, url="unused").notify(future)
        self.assertEqual(b.list(), [])

    def test_activity_uses_one_snapshot(self):
        source = Path(__file__).resolve().parents[1] / "examples/accounts.py"
        example = runpy.run_path(shutil.copy(source, self.root))
        Queue.provision(example["_files"]["north"], principal="north")
        member = ("north", "observer")
        controls = example["_controls"](member)
        queue = controls.queue
        for index in range(5):
            queue.submit(example["partition"], str(index), index)
        with patch.object(queue, "transaction", wraps=queue.transaction) as read:
            self.assertEqual(len(controls.activity(member)), 5)
            read.assert_called_once_with(read=True)
        self.assertEqual(controls.activity(("south", "operator")), [])

    def test_service(self):
        source = Path(__file__).resolve().parents[1] / "examples/accounts.py"
        shutil.copy(source, self.root)
        subprocess.run(
            [sys.executable, "-I", "accounts.py"], cwd=self.root, check=True, timeout=10
        )
        # Re-running after only one account was provisioned must be safe.
        subprocess.run(
            [sys.executable, "-I", "accounts.py"], cwd=self.root, check=True, timeout=10
        )
        server = self.enterContext(
            subprocess.Popen(
                ["hug", "serve", "accounts.py"],
                cwd=self.root,
                stdout=subprocess.PIPE,
                text=True,
            )
        )
        self.addCleanup(server.terminate)
        origin = server.stdout.readline().strip().rstrip("/")
        self.assertTrue(origin.startswith("http://127.0.0.1:"), origin)

        def post(account, route, **data):
            response = hug.use.HTTP(
                origin, headers={"Authorization": "synthetic-" + account}
            ).post("/" + route, **data)
            self.assertNotIn("private", str(response.data))
            return response

        def refresh(account, rows):
            reply = post(account, "refresh", batch="same", rows=rows)
            self.assertEqual(reply.status_code, 200, reply)
            return reply.data

        for account in ("unknown", "observer"):
            self.assertEqual(
                post(account, "refresh", batch="same", rows=1).status_code, 403
            )
        with ThreadPoolExecutor(4) as pool:
            north, south, repeated, again = pool.map(
                refresh, ["north", "south"] * 2, [23, 57] * 2
            )
            self.assertEqual((north, south), (repeated, again))
            self.assertNotEqual(north, south)
            for actor, foreign in (
                ("north", south),
                ("south", north),
                ("observer", south),
            ):
                for action in (
                    "inspect",
                    "logs",
                    "result",
                    "schedule",
                    "dependencies",
                    "cancel",
                    "retry",
                    "resume",
                ):
                    self.assertEqual(
                        post(
                            actor, "dashboard", command=action + " " + foreign
                        ).status_code,
                        403,
                    )
                self.assertEqual(post(actor, "run_job", job=foreign).status_code, 403)
                self.assertEqual(
                    post(actor, "event_lines", job=foreign, offset=0).status_code, 403
                )
            self.assertEqual(post("observer", "run_job", job=north).status_code, 403)
            claims = list(
                pool.map(
                    lambda pair: post(pair[0], "run_job", job=pair[1]).data,
                    [("north", north), ("south", south)] * 2,
                )
            )
            self.assertEqual(sorted(claims[::2]), [False, True])
            self.assertEqual(sorted(claims[1::2]), [False, True])
        for actor, own, foreign, rows in (
            ("north", north, south, 23),
            ("south", south, north, 57),
        ):
            for action in ("list", "activity"):
                view = post(actor, "dashboard", command=action).data
                self.assertIn(own, view)
                self.assertNotIn(foreign, view)
            self.assertEqual(
                str(post(actor, "dashboard", command="result " + own).data), str(rows)
            )
        lines = post("observer", "event_lines", job=north, offset=0).data
        self.assertEqual(
            [json.loads(line)["kind"] for line in lines],
            ["queued", "running", "progress", "done"],
        )
        self.assertIn(north, post("observer", "dashboard", command="activity").data)
        self.assertEqual(
            post("observer", "dashboard", command="result " + north).status_code, 403
        )

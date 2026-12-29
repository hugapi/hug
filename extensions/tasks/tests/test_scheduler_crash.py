"""A killed scheduler cannot leave a runnable graph with a stale timer."""

import os
import signal
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from hug_tasks import Queue, defer, depends, every, task
from hug_tasks.schedule import tick

START = datetime(2026, 1, 1, tzinfo=UTC)
DUE = START + timedelta(minutes=1)


@task()
def prepare():
    return 42


@every(60)
@depends(prepare)
@task()
def publish():
    defer("manifest", 42)


class Interrupted(Queue):
    @contextmanager
    def transaction(self, *, read=False):
        with super().transaction(read=read) as db:
            if not read:
                db.create_function(
                    "interrupt_tick", 0, lambda: os.kill(os.getpid(), signal.SIGKILL)
                )
                db.execute("""create temp trigger if not exists interrupt
                    before update on main.timers begin select interrupt_tick(); end""")
            yield db


@unittest.skipUnless(os.name == "posix", "requires SIGKILL")
class Scheduler(unittest.TestCase):
    def test_interrupted_graph(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "jobs"
        queue = Queue.provision(path, principal="north")
        queue.register(publish)
        tick(queue, START)

        def poll(actor):
            return subprocess.run(
                [sys.executable, "-I", __file__, str(path), str(actor)],
                check=False,
                timeout=20,
            ).returncode

        self.assertEqual(poll("interrupt"), -signal.SIGKILL)
        self.assertEqual(queue.list(), [])
        with queue.transaction(read=True) as db:
            self.assertEqual(
                db.execute("select due from timers").fetchone()[0], DUE.timestamp()
            )
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(list(pool.map(poll, range(6))), [0] * 6)
        jobs = queue.list()
        self.assertEqual([j["name"] for j in jobs], ["prepare", "publish"])
        for job in jobs:
            self.assertEqual((job["state"], job["attempt"]), ("done", 1))
        self.assertEqual(len(queue.outbox.list()), 1)


if __name__ == "__main__":
    _, store, worker = sys.argv
    cls = Interrupted if worker == "interrupt" else Queue
    instance = cls(store, principal="north", actor=worker)
    instance.register(publish)
    tick(instance, DUE)
    instance.drain()

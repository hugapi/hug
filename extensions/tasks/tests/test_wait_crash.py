"""Lose a worker during a real future wait, then recover on a separate handle."""

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from hug_tasks import Future, Queue, task


@task()
def wait_for_job(job: str):
    return Future(queue, job).result()


@task()
def independent():
    return 42


@unittest.skipUnless(os.name == "posix", "requires SIGKILL")
class WaitCrash(unittest.TestCase):
    def test_abandoned_wait(self):
        store = Path(self.enterContext(tempfile.TemporaryDirectory())) / "queue"
        local = Queue(store)
        child = local.submit(independent)
        parent = local.submit(wait_for_job, child.id)
        with subprocess.Popen(
            [sys.executable, "-I", __file__, store, parent.id],
        ) as process:
            try:
                deadline = time.monotonic() + 10
                while True:
                    with local.transaction(read=True) as db:
                        if db.execute(
                            "select 1 from waits where job=? and target=?",
                            (parent.id, child.id),
                        ).fetchone():
                            break
                    if time.monotonic() > deadline or process.poll() is not None:
                        self.fail("Worker did not register a wait")
                    time.sleep(0.02)
            finally:
                process.kill()
        self.assertEqual(process.returncode, -signal.SIGKILL)
        deadline = time.monotonic() + 5
        while parent.status() == "running" and time.monotonic() < deadline:
            local.run_one({parent.id})
            time.sleep(0.02)
        self.assertEqual(parent.status(), "uncertain")
        self.assertEqual(child.status(), "queued")
        with local.transaction(read=True) as db:
            self.assertEqual(db.execute("select count(*) from waits").fetchone()[0], 0)
        local.drain()
        self.assertEqual(child.result(0), 42)


if __name__ == "__main__":
    queue = Queue(sys.argv[1], lease=0.6)
    queue.register(wait_for_job)
    queue.run_one({sys.argv[2]})

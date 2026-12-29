"""One private Hug execution operation drives a registered worker."""

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from hug_tasks import Controls, Queue

import hug


@unittest.skipUnless(os.name == "posix", "Unix execution transport")
class Remote(unittest.TestCase):
    def test_worker(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        endpoint = path / "jobs.sock"
        (path / "app.py").write_text("""from pathlib import Path
from hug_tasks import Queue,task
@task()
def double(value:int)->int:
    return value*2

def run_next()->bool:
    queue=Queue(Path(__file__).with_name("jobs.sqlite3"))
    queue.register(double)
    return queue.run_one()
""")
        module = hug.extensions.load_application(path / "app.py")
        queue = Queue(path / "jobs.sqlite3")
        future = queue.submit(module.double, 21)
        with subprocess.Popen(
            ["hug", "serve", "run_next", "--socket", endpoint],
            cwd=path,
            stdout=subprocess.PIPE,
        ) as server:
            try:
                end = time.monotonic() + 10
                while not endpoint.is_socket():
                    if time.monotonic() > end or server.poll() is not None:
                        self.fail("Execution socket unavailable")
                    time.sleep(0.02)
                client = hug.use.Socket(endpoint)
                self.assertTrue(client.run_next())
                self.assertFalse(client.run_next())
                self.assertEqual(future.result(2), 42)
            finally:
                server.terminate()
        view = Controls(
            queue,
            authorize=lambda actor, action, job: actor == "owner" and job == future.id,
        )
        with self.assertRaises(PermissionError):
            view.request("reader", "events", future.id)
        with self.assertRaises(PermissionError):
            view.request("owner", "result", future.id)
        self.assertEqual(view.request("owner", "inspect", future.id)["state"], "done")

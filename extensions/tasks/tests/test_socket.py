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
from hug_tasks import Controls,Queue,task
@task()
def double(value:int)->int:
    return value*2

def run_job(job:str)->bool:
    queue=Queue(Path(__file__).with_name("jobs.sqlite3"))
    queue.register(double)
    controls=Controls(queue,authorize=lambda actor,action,key:actor=="socket-owner" and action=="run")
    return controls.run("socket-owner",job)
""")
        module = hug.extensions.load_application(path / "app.py")
        queue = Queue(path / "jobs.sqlite3")
        future = queue.submit(module.double, 21)
        other = queue.submit(module.double, 3)
        (path / "pyproject.toml").write_text(
            '[tool.hug.extensions]\nenabled=["hug-tasks"]'
        )
        with subprocess.Popen(
            ["hug", "serve", "run_job", "--socket", endpoint],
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
                result = subprocess.run(
                    ["hug", "worker", "--socket", endpoint, "--job", future.id],
                    cwd=path,
                    timeout=10,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.stdout.strip(), "true")
                self.assertFalse(client.run_job(future.id))
                self.assertEqual(other.status(), "queued")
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

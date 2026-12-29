"""SSE over the existing Hug HTTP adapter, with a synthetic owner."""

import os
import subprocess
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path

from hug_tasks import Queue

import hug


class Events(unittest.TestCase):
    def test_http(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        queue = Queue(root / "jobs")

        @hug.task()
        def count() -> int:
            hug.progress(0.5, "private message")
            return 217

        future = queue.submit(count)
        queue.drain()
        (root / "feed.py").write_text(
            """from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
import hug
from hug_tasks import Queue,Controls

def identify(request):
    if request.authorization!="synthetic":
        raise PermissionError()
    return "owner"

@dataclass
class Event:
    kind:str
    offset:int

@hug.stream("/feed",format="sse",provide={"_actor":identify})
def feed(job:str,*,_actor)->Iterator[Event]:
    queue=Queue(Path(__file__).with_name("jobs"))
    controls=Controls(queue,authorize=lambda actor,action,key:actor=="owner" and key==JOB)
    for event in controls.follow(_actor,job):
        yield Event(event["kind"],event["offset"])
""".replace("JOB", repr(future.id))
        )
        with subprocess.Popen(
            ["hug", "serve", "feed.py"],
            cwd=root,
            stdout=subprocess.PIPE,
            env=dict(os.environ),
            text=True,
        ) as child:
            try:
                origin = (
                    child.stdout.readline().strip().removeprefix("http://").rstrip("/")
                )
                self.assertTrue(origin.startswith("127.0.0.1:"), origin)
                for headers, success in (
                    ({}, False),
                    ({"Authorization": "synthetic"}, True),
                ):
                    conn = HTTPConnection(origin, timeout=5)
                    try:
                        conn.request("GET", "/feed?job=" + future.id, headers=headers)
                        with conn.getresponse() as response:
                            data = response.read()
                            self.assertNotIn(b"private message", data)
                            self.assertNotIn(b"217", data)
                            if success:
                                self.assertEqual(response.status, 200, data)
                                self.assertIn(b"progress", data)
                                self.assertIn(b"done", data)
                            else:
                                self.assertIn(response.status, (401, 403))
                    finally:
                        conn.close()
            finally:
                child.terminate()

    def test_remote_worker(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        queue = Queue(root / "jobs")

        @hug.task()
        def double(value: int) -> int:
            return value * 2

        other = queue.submit(double, 19)
        allowed = queue.submit(double, 21)
        (root / "service.py").write_text(
            """from pathlib import Path
import hug
from hug_tasks import Queue, Controls

def identify(request):
    if request.authorization != "synthetic":
        raise PermissionError()
    return "operator"

@hug.task()
def double(value: int) -> int:
    return value * 2

@hug.post("/run_job", provide={"_actor": identify})
def run_job(job: str, *, _actor) -> bool:
    queue = Queue(Path(__file__).with_name("jobs"))
    queue.register(double)
    controls = Controls(queue, authorize=lambda actor, action, key:
        actor == "operator" and action == "run" and key == JOB)
    return controls.run(_actor, job)
""".replace("JOB", repr(allowed.id))
        )
        with subprocess.Popen(
            ["hug", "serve", "service.py"], cwd=root, stdout=subprocess.PIPE, text=True
        ) as child:
            try:
                origin = child.stdout.readline().strip().rstrip("/")
                self.assertTrue(origin.startswith("http://127.0.0.1:"), origin)
                guest = hug.use.HTTP(origin)
                worker = hug.use.HTTP(origin, headers={"Authorization": "synthetic"})
                self.assertIn(
                    guest.post("/run_job", job=allowed.id).status_code, (401, 403)
                )
                denied = worker.post("/run_job", job=other.id)
                self.assertIn(denied.status_code, (401, 403))
                self.assertEqual(allowed.status(), "queued")
                for expected in (True, False):
                    response = worker.post("/run_job", job=allowed.id)
                    self.assertEqual(response.status_code, 200, response)
                    self.assertIs(response.data, expected)
                self.assertEqual(allowed.result(1), 42)
                self.assertEqual(other.status(), "queued")
            finally:
                child.terminate()

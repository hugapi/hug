"""SSE over the existing Hug HTTP adapter, with a synthetic owner."""

import asyncio
import importlib.util
import json
import os
import signal
import subprocess
import tempfile
import time
import unittest
from concurrent.futures import CancelledError
from http.client import HTTPConnection
from pathlib import Path
from threading import Event
from unittest.mock import patch

from hug_tasks import Controls, Queue, follow_service

import hug


class Events(unittest.TestCase):
    def test_cursor_and_revocation(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        queue = Queue(root / "jobs")

        @hug.task()
        def count():
            return 1

        first = queue.submit(count)
        other = queue.submit(count)
        with queue.transaction() as db:
            for index in range(256):
                queue.event(db, first.id, "progress", index / 256)
                queue.event(db, other.id, "progress", 0.0)
        queue.drain()
        events = list(first.follow())
        self.assertEqual(len(events), 259)
        self.assertEqual([e["offset"] for e in events], list(range(1, 260)))
        self.assertEqual(set(events[0]), {"stamp", "kind", "fraction", "offset"})
        self.assertEqual(list(first.follow(offset=127)), events[127:])
        self.assertEqual(list(first.follow(offset=len(events))), [])
        for offset in (-1, True, 260, 2**63):
            with self.assertRaisesRegex(ValueError, "offset"):
                next(first.follow(offset=offset))
        allowed = {first.id}
        view = Controls(
            queue,
            authorize=lambda actor, action, job: (
                actor == "owner" and action == "events" and job in allowed
            ),
        )

        def read(job, offset):
            return view.event_lines("owner", job, offset=offset)

        self.assertEqual(len(read(first.id, 0)), 128)
        self.assertEqual(list(follow_service(read, first.id)), events)
        self.assertEqual(list(follow_service(read, first.id, offset=125)), events[125:])
        stream = view.follow("owner", first.id, offset=2)
        self.assertEqual(next(stream), events[2])
        allowed.clear()
        with self.assertRaises(PermissionError):
            next(stream)
        with self.assertRaises(PermissionError):
            next(view.follow("owner", "missing"))

    def test_page_boundaries_revocation_and_interruption(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        queue = Queue(root / "jobs")

        @hug.task()
        def count():
            return 1

        job = queue.submit(count)
        with queue.transaction() as db:
            for _ in range(253):
                queue.event(db, job.id, "progress", 0.5)
        queue.drain()
        events = list(job.follow())
        self.assertEqual(len(events), 256)
        view = Controls(queue, authorize=lambda *args: True)
        requests = []

        def read(key, offset):
            requests.append(offset)
            return view.event_lines("owner", key, offset=offset)

        for offset in (0, 128):
            requests.clear()
            self.assertEqual(
                list(follow_service(read, job.id, offset=offset)), events[offset:]
            )
            self.assertEqual(requests, list(range(offset, 257, 128)))

        grants = iter([True] * 64 + [False])
        revoked = Controls(queue, authorize=lambda *args: next(grants))
        with self.assertRaises(PermissionError):
            revoked.event_lines("owner", job.id)

        def interrupt(key, offset):
            if offset:
                requests.append(offset)
                raise ConnectionError()
            return read(key, offset)

        requests.clear()
        stream = follow_service(interrupt, job.id)
        self.assertEqual([next(stream) for _ in range(128)], events[:128])
        with self.assertRaises(ConnectionError):
            next(stream)
        self.assertEqual(requests, [0, 128])

    def test_malformed_remote_batch_releases_nothing(self):
        first = {"stamp": 1, "offset": 1, "kind": "queued", "fraction": None}
        second = {"stamp": 2, "offset": 2, "kind": "progress", "fraction": 0.25}
        for bad in (
            first,
            second | {"secret": "private"},
            second | {"offset": 3},
            second | {"kind": "private"},
            second | {"fraction": float("nan")},
            second | {"fraction": True},
            second | {"stamp": None},
            second | {"kind": "heartbeat", "fraction": None, "offset": 1},
        ):

            def read(job, offset, bad=bad):
                return [json.dumps(first), json.dumps(bad)]

            with (
                self.subTest(bad=bad),
                self.assertRaisesRegex(ValueError, "^Unexpected task event response$"),
            ):
                next(follow_service(read, "job"))

        for value in (None, 1, "private", ["not json"], ["[" * 1024], [""] * 129):
            with self.assertRaisesRegex(ValueError, "Unexpected task event"):
                next(follow_service(lambda *args, value=value: value, "job"))

    def test_cancelled_observer_does_not_cancel_work(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        queue = Queue(root / "jobs")

        @hug.task()
        def count():
            return 1

        job = queue.submit(count)
        view = Controls(queue, authorize=lambda *args: True)
        with queue.transaction() as db:
            queue.event(db, job.id, "progress", 0.1)
        for stream in (
            job.follow(),
            view.follow("observer", job.id),
            follow_service(
                lambda key, offset: view.event_lines("observer", key, offset=offset),
                job.id,
            ),
        ):
            stopped = Event()
            with hug.extensions.execution(lambda item: None, stopped.is_set):
                self.assertEqual(next(stream)["kind"], "queued")
                stopped.set()
                with self.assertRaises(CancelledError):
                    next(stream)
            self.assertEqual(job.status(), "queued")

    def test_idle_revocation(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        queue = Queue(root / "jobs")

        @hug.task()
        def count():
            return 1

        job = queue.submit(count)
        allowed = True
        view = Controls(queue, authorize=lambda *args: allowed)

        def read(key, offset):
            return view.event_lines("owner", key, offset=offset)

        for follower in (job.follow, lambda **kw: follow_service(read, job.id, **kw)):
            with self.assertRaisesRegex(ValueError, "interval"):
                next(follower(interval=1e300))
            stopped = Event()
            with (
                hug.extensions.execution(lambda item: None, stopped.is_set),
                patch(
                    "time.sleep", side_effect=lambda seconds, flag=stopped: flag.set()
                ) as sleep,
                self.assertRaises(CancelledError),
            ):
                next(follower(offset=1, interval=30))
            sleep.assert_called_once_with(0.1)
        stream = view.follow("owner", job.id, offset=1, interval=0.01)
        heartbeat = next(stream)
        self.assertEqual((heartbeat["kind"], heartbeat["offset"]), ("heartbeat", 1))
        allowed = False
        with self.assertRaises(PermissionError):
            next(stream)
        self.assertEqual(len(job.progress()), 1)

    def test_live_cli(self):
        from concurrent.futures import ThreadPoolExecutor

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "pyproject.toml").write_text(
            '[tool.hug.extensions]\nenabled=["hug-tasks"]'
        )
        queue = Queue(root / ".hug-tasks/jobs.sqlite3")

        @hug.task()
        def count():
            hug.progress(0.5, "private")
            return "private result"

        future = queue.submit(count)
        cmd = ["hug", "tasks", "logs", future.id, "--follow"]
        with (
            ThreadPoolExecutor(1) as pool,
            subprocess.Popen(cmd, cwd=root, stdout=subprocess.PIPE) as reader,
        ):
            try:
                event = json.loads(
                    pool.submit(reader.stdout.readline).result(timeout=8)
                )
                self.assertEqual(event["kind"], "queued")
                self.assertEqual(future.status(), "queued")
                queue.drain()
                text = reader.communicate(timeout=8)[0]
                self.assertNotIn(b"private", text)
                self.assertEqual(reader.returncode, 0)
            finally:
                if reader.poll() is None:
                    reader.kill()
        if os.name == "posix":
            pending = queue.submit(count)
            with subprocess.Popen(
                [*cmd[:3], pending.id, "--follow"],
                cwd=root,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            ) as listener:
                try:
                    with ThreadPoolExecutor(1) as pool:
                        line = pool.submit(listener.stdout.readline)
                        try:
                            self.assertIn(b"queued", line.result(timeout=8))
                        finally:
                            listener.send_signal(signal.SIGINT)
                    _, err = listener.communicate(timeout=8)
                    self.assertNotIn(b"Traceback", err)
                    self.assertIn(listener.returncode, (130, -signal.SIGINT))
                    self.assertEqual(pending.status(), "queued")
                finally:
                    if listener.poll() is None:
                        listener.kill()
        resumed = subprocess.check_output([*cmd, "--after", "1"], cwd=root, timeout=8)
        self.assertEqual(resumed, text)
        self.assertEqual(
            [json.loads(line) for line in resumed.splitlines()],
            list(future.follow(offset=1)),
        )

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_authorized_mcp_progress(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        queue = Queue(root / "jobs")

        @hug.task()
        def count():
            hug.progress(0.5, "private details")
            end = time.monotonic() + 8
            while not (root / "received").exists():
                if time.monotonic() > end:
                    raise TimeoutError
                time.sleep(0.02)
            hug.progress(1, "private result")
            return "private result"

        visible = queue.submit(count)
        hidden = queue.submit(count)
        (root / "watch.py").write_text(
            """
from pathlib import Path
from hug_tasks import Controls, Queue
import hug

@hug.mcp()
def watch(job: str) -> str:
    view=Controls(Queue(Path(__file__).with_name("jobs")),
        authorize=lambda actor, action, key: actor=="observer" and key==VISIBLE and action in ("events","inspect"))
    for event in view.follow("observer",job,interval=.03):
        if event["fraction"] is not None:
            hug.progress(event["fraction"])
    return view.request("observer","inspect",job)["state"]
""".replace("VISIBLE", repr(visible.id))
        )

        async def exercise():
            events = []

            async def record(progress, total, message):
                events.append((progress, total, message))
                (root / "received").touch()

            server = StdioServerParameters(
                command="hug", args=["mcp", "watch.py"], cwd=root
            )
            async with (
                asyncio.timeout(20),
                stdio_client(server) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                denied = await client.call_tool(
                    "watch", {"job": hidden.id}, progress_callback=record
                )
                self.assertTrue(denied.isError)
                self.assertFalse(events)
                result, claimed = await asyncio.gather(
                    client.call_tool(
                        "watch", {"job": visible.id}, progress_callback=record
                    ),
                    asyncio.to_thread(queue.run_one, {visible.id}),
                )
                self.assertTrue(claimed)
                self.assertEqual(result.structuredContent, {"result": "done"})
                self.assertEqual(events, [(0.5, 1, None), (1, 1, None)])
                self.assertNotIn("private", str(result))
                self.assertEqual(hidden.status(), "queued")

        asyncio.run(exercise())

    def test_http(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        queue = Queue(root / "jobs")

        @hug.task()
        def count() -> int:
            hug.progress(0.5, "private message")
            return 217

        future = queue.submit(count)
        queue.drain()
        idle = queue.submit(count)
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
    fraction:float | None

@hug.stream("/feed",format="sse",provide={"_actor":identify})
def feed(job:str,offset:int=0,*,_actor)->Iterator[Event]:
    queue=Queue(Path(__file__).with_name("jobs"))
    controls=Controls(queue,authorize=lambda actor,action,key:actor=="owner" and key in JOB)
    for event in controls.follow(_actor,job,offset=offset,interval=.03):
        yield Event(event["kind"],event["offset"],event["fraction"])


@hug.get("/ping")
def ping()->str:
    return "ok"
""".replace("JOB", repr((future.id, idle.id)))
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
                # More abandoned readers than the server has stream permits.
                for _ in range(40):
                    conn = HTTPConnection(origin, timeout=3)
                    try:
                        conn.request(
                            "GET",
                            "/feed?job=" + idle.id + "&offset=1",
                            headers={"Authorization": "synthetic"},
                        )
                        with conn.getresponse() as response:
                            self.assertEqual(response.status, 200)
                            self.assertIn(b"heartbeat", response.readline())
                    finally:
                        conn.close()
                    time.sleep(0.03)
                conn = HTTPConnection(origin, timeout=3)
                try:
                    conn.request("GET", "/ping")
                    with conn.getresponse() as response:
                        self.assertEqual(response.status, 200)
                finally:
                    conn.close()
                self.assertEqual(idle.status(), "queued")
                for headers, success in (
                    ({}, False),
                    ({"Authorization": "synthetic"}, True),
                ):
                    conn = HTTPConnection(origin, timeout=5)
                    try:
                        conn.request(
                            "GET",
                            "/feed?job=" + future.id + "&offset=2",
                            headers=headers,
                        )
                        with conn.getresponse() as response:
                            data = response.read()
                            self.assertNotIn(b"private message", data)
                            self.assertNotIn(b"217", data)
                            if success:
                                self.assertEqual(response.status, 200, data)
                                self.assertNotIn(b"queued", data)
                                self.assertNotIn(b"running", data)
                                self.assertIn(b"0.5", data)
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

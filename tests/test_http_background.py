"""Response-local callbacks through the installed native router."""

import asyncio
import io
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import asynccontextmanager, contextmanager, redirect_stderr
from dataclasses import dataclass
from pathlib import Path

import hug
from test_runtime import api_request, server


@dataclass
class Item:
    sku: str
    cost: int
    _owner: str


class Background(unittest.TestCase):
    def test_guide_in_a_fresh_interpreter(self):
        # unittest has already imported threading. A plain script may first
        # need the event loop on a native scheduler thread.
        guide = Path(__file__).resolve().parents[1] / "docs/http-responses.md"
        examples = re.findall(
            r"```python\n(.*?)```", guide.read_text(encoding="utf-8"), re.DOTALL
        )
        check = """
import sys
create(7, 2)
lookup(7)
assert not lookups
with hug.TestClient(sys.modules[__name__]) as client:
    assert client.get("/lookup/7").json() == {"sku": "7", "count": 2}
    assert client.get("/lookup/8").status_code == 404
assert lookups == {7: 1}
import threading
assert threading.current_thread() is threading.main_thread()
"""
        result = subprocess.run(
            [sys.executable, "-IB", "-c", "\n".join([*examples, check])],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Exception ignored", result.stderr)

    def test_success_after_request_cleanup_and_before_application_close(self):
        events = []
        app = hug.Group()

        @app.lifespan
        async def session():
            events.append("open")
            yield
            events.append("close")

        @asynccontextmanager
        async def authorize(request):
            try:
                yield "private"
            finally:
                await asyncio.sleep(0)
                events.append("released")

        @app.post("/items", status=201, include=["sku"], provide={"_owner": authorize})
        async def create(sku: str, *, _owner) -> hug.Response[Item]:
            async def record():
                await asyncio.sleep(0.01)
                events.append(sku)

            return hug.Response(Item(sku, 42, _owner), background=record)

        self.assertNotIn("background", str(hug.openapi(app)))
        self.assertEqual(events, [])
        with hug.TestClient(app) as client:
            response = client.post("/items", json={"sku": "A"})
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.json(), {"sku": "A"})
        self.assertEqual(events, ["open", "released", "A", "close"])

    def test_dropped_or_invalid_responses_never_run_work(self):
        app = hug.Group()
        calls = []

        @contextmanager
        def authorize(request):
            if request.authorization == "deny":
                raise PermissionError
            yield
            if request.authorization == "cleanup":
                raise RuntimeError("private")

        @app.get("/item", provide={"_actor": authorize})
        @hug.ensure(lambda result: result != "invalid")
        def read(mode: str, *, _actor) -> hug.Response[str]:
            async def record():
                calls.append(mode)

            if mode == "sync":
                return hug.Response(mode, background=lambda: calls.append(mode))
            if mode == "projection":
                return hug.Response(42, background=record)
            if mode == "metadata":
                return hug.Response(mode, headers={"X": "\n"}, background=record)
            status = 409 if mode == "conflict" else 200
            return hug.Response(mode, status=status, background=record)

        @app.get("/late", timeout_ms=20)
        def late() -> hug.Response[str]:
            async def record():
                calls.append("late")

            time.sleep(0.1)
            return hug.Response("late", background=record)

        with hug.TestClient(app) as client:
            for mode, status in (
                ("deny", 403),
                ("cleanup", 500),
                ("projection", 500),
                ("invalid", 500),
                ("metadata", 500),
                ("sync", 500),
                ("conflict", 409),
            ):
                with self.subTest(mode=mode):
                    response = client.get(
                        "/item", params={"mode": mode}, headers={"Authorization": mode}
                    )
                    self.assertEqual(response.status_code, status)
            self.assertEqual(client.get("/late").status_code, 504)
        self.assertEqual(calls, [])

    def test_client_capacity_is_local_and_shutdown_waits_for_cancellation(self):
        app = hug.Group()
        events = []
        full = threading.Event()

        @app.lifespan
        def session():
            yield
            events.append("close")

        @app.get("/item")
        def read(sku: int) -> hug.Response[int]:
            async def wait():
                events.append(sku)
                if sku == 15:
                    full.set()
                if sku == 17:
                    return
                try:
                    await asyncio.Event().wait()
                finally:
                    await asyncio.sleep(0)
                    events.append("cancelled")

            return hug.Response(sku, background=wait)

        with hug.TestClient(app) as client:
            for sku in range(16):
                self.assertEqual(client.get(f"/item?sku={sku}").json(), sku)
            self.assertTrue(full.wait(2))
            self.assertEqual(client.get("/item?sku=16").json(), 16)
            with hug.TestClient(app) as other:
                self.assertEqual(other.get("/item?sku=17").json(), 17)
            self.assertEqual(events, [*range(16), 17, "close"])
        self.assertEqual(events[-17:], ["cancelled"] * 16 + ["close"])

    def test_blocking_collection_drains_before_lifespan_exit(self):
        app = hug.Group()
        events = []
        started = threading.Event()
        release = threading.Event()

        @app.lifespan
        def resource():
            events.append("open")
            yield
            events.append("close")

        def write():
            started.set()
            release.wait(5)
            events.append("finished")

        @app.get("/item")
        def read() -> hug.Response[int]:
            tasks = hug.BackgroundTasks()
            tasks.add_task(write)
            tasks.add_task(events.append, "cancelled step ran")
            return hug.Response(1, background=tasks)

        with hug.TestClient(app) as client:
            self.assertEqual(client.get("/item").json(), 1)
            self.assertTrue(started.wait(2))
            # Hold the thread past the 250 ms shutdown grace period.
            timer = threading.Timer(0.5, release.set)
            timer.start()
            self.addCleanup(timer.join)
        self.assertEqual(events, ["open", "finished", "close"])

    def test_callback_timeout_is_private_and_worker_continues(self):
        app = hug.Group()
        cleaning = threading.Event()
        finished = threading.Event()

        @app.get("/slow")
        def slow() -> hug.Response[int]:
            async def wait():
                try:
                    await asyncio.Event().wait()
                finally:
                    cleaning.set()
                    # Shutdown must not interrupt cleanup begun by the timeout.
                    await asyncio.sleep(0.4)
                    finished.set()

            return hug.Response(1, background=wait)

        @app.get("/ping")
        def ping() -> int:
            return 2

        with redirect_stderr(io.StringIO()) as log, hug.TestClient(app) as client:
            self.assertEqual(client.get("/slow").json(), 1)
            self.assertTrue(cleaning.wait(8))
            self.assertEqual(client.get("/ping").json(), 2)
        self.assertTrue(finished.is_set())
        self.assertIn("timed out", log.getvalue())

    @unittest.skipIf(os.name == "nt", "Windows test server uses forced termination")
    def test_loopback_failure_and_graceful_stop(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "app.py").write_text(APP)
            log = root / "log"
            events = root / "events"
            with server(root, "app.py", dev=True, stderr_path=log) as host:
                for mode in ("fail", "hold"):
                    self.assertEqual(
                        api_request(host, f"/item?mode={mode}"), (200, b'{"sku":"A"}')
                    )
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    if events.exists() and "hold" in events.read_text():
                        break
                    time.sleep(0.01)
                self.assertEqual(events.read_text().splitlines(), ["fail", "hold"])
            self.assertEqual(
                events.read_text().splitlines(), ["fail", "hold", "cancel", "close"]
            )
            self.assertIn("background callback failed", log.read_text())
            self.assertNotIn("private", log.read_text())


APP = """
import asyncio
import hug

def note(value):
    with open("events", "a") as stream:
        print(value, file=stream)

@hug.lifespan
def session():
    yield
    note("close")

@hug.get("/item")
def read(mode: str) -> hug.Response[dict[str, str]]:
    async def record():
        note(mode)
        if mode == "fail":
            raise RuntimeError("private")
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)
            note("cancel")

    return hug.Response({"sku": "A", "_secret": "private"}, background=record)
"""

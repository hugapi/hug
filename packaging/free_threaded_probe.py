"""Exercise an installed experimental wheel with the interpreter's default GIL mode."""

import importlib
import json
import sys
import sysconfig
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_async_interrupts import APP
from test_runtime import api_request, server

PROBE = (
    APP
    + """
import sys
import threading
from contextvars import ContextVar

lock = threading.Lock()
seen = set()
barrier = threading.Barrier(8, timeout=4)
actor = ContextVar("actor")


@hug.get("/ticket")
def ticket(number: int):
    barrier.wait()
    with lock:
        if number in seen:
            raise ValueError("Repeated ticket")
        seen.add(number)
    return [number, sys._is_gil_enabled(), threading.get_ident()]


@asynccontextmanager
async def identify(request):
    token = actor.set(request.authorization)
    try:
        await asyncio.sleep(0)
        yield request.authorization
    finally:
        await asyncio.sleep(0)
        actor.reset(token)


@hug.get("/identity", provide={"_account": identify})
async def identity(*, _account):
    await asyncio.sleep(0)
    return [_account, actor.get(), sys._is_gil_enabled()]


@hug.get("/gil")
async def gil():
    return sys._is_gil_enabled()
"""
)


class FreeThreadedProbe(unittest.TestCase):
    def test_worker(self):
        self.assertFalse(sys._is_gil_enabled())
        for name in (
            "hug",
            "hug._native",
            "hug._worker",
            "hug._async",
            "hug.store",
            "sqlite3",
            "asyncio",
        ):
            importlib.import_module(name)
            self.assertFalse(sys._is_gil_enabled(), name)

        project = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (project / "app.py").write_text(PROBE, encoding="utf-8")
        host = self.enterContext(server(project, "app.py", dev=True))
        clients = self.enterContext(ThreadPoolExecutor(max_workers=8))

        def ticket(number):
            status, body = api_request(host, f"/ticket?number={number}")
            self.assertEqual(status, 200)
            received, enabled, thread = json.loads(body)
            self.assertEqual(received, number)
            self.assertIs(enabled, False)
            return thread

        def identity(number):
            label = str(number)
            status, body = api_request(host, "/identity", Authorization=label)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), [label, label, False])

        def exercise(path):
            expected = (200, b"false") if path == "/gil" else (500, b"")
            self.assertEqual(api_request(host, path), expected)

        for start in range(0, 80, 8):
            self.assertEqual(len(set(clients.map(ticket, range(start, start + 8)))), 8)
        list(clients.map(identity, range(160)))
        paths = ["/sync", "/failure?nested=true", "/failure?nested=false", "/gil"]
        list(clients.map(exercise, paths * 20))
        status, body = api_request(host, "/state")
        self.assertEqual(status, 200)
        self.assertCountEqual(json.loads(body), ["open"] + ["borrow", "release"] * 40)
        self.assertFalse((project / "closed").exists())
        self.assertEqual(api_request(host, "/gil"), (200, b"false"))


if __name__ == "__main__":
    if not sysconfig.get_config_var("Py_GIL_DISABLED"):
        raise SystemExit("Use a free-threaded CPython with the matching Hug wheel.")
    if not sys.flags.isolated or "gil" in sys._xoptions:
        raise SystemExit("Run with -I and without a GIL override.")
    unittest.main()

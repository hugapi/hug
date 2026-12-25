"""Exercise callback and provider lifetimes in an installed loopback worker."""

import json
import socket
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path

from test_runtime import api_request, server

DECORATED = """
import asyncio
from functools import wraps
import hug

def wrapper(fn):
    @wraps(fn)
    def run(*args, **kwargs):
        global wrapper_calls
        wrapper_calls += 1
        return fn(*args, **kwargs)
    return run

calls = wrapper_calls = 0

@hug.post("/double")
@wrapper
async def double(value: int):
    global calls
    calls += 1
    await asyncio.sleep(0)
    if value < 0:
        raise TimeoutError("application timeout")
    return [value * 2, calls, wrapper_calls]
"""

SCOPED = """
import asyncio
import socket
from contextlib import asynccontextmanager, contextmanager
import hug

release = asyncio.Event()

@contextmanager
def resource(request):
    with socket.create_connection(("127.0.0.1", PORT), timeout=15) as gate:
        gate.sendall(b"opened\\n")
        try:
            yield gate
        finally:
            gate.sendall(b"closed\\n")

@asynccontextmanager
async def task_scope(request):
    task = asyncio.current_task()
    receipt = [task]
    try:
        yield receipt
    finally:
        await asyncio.sleep(0)
        assert asyncio.current_task() is task
        receipt[1].sendall(b"task closed\\n")

@hug.post("/wait", provide={"_gate": resource, "_task": task_scope})
async def wait(ticket: int, *, _gate, _task):
    assert _task[0] is asyncio.current_task()
    _task.append(_gate)
    _gate.sendall(b"waiting\\n")
    try:
        await release.wait()
        return ticket
    except asyncio.CancelledError:
        _gate.sendall(b"cancelled\\n")
        raise
    finally:
        _gate.sendall(b"cleaning\\n")
        await release.wait()
        _gate.sendall(b"cleaned\\n")

@hug.post("/release")
async def unblock():
    release.set()
    return True

@hug.post("/write", provide={"_gate": resource})
def write(*, _gate):
    _gate.sendall(b"writing\\n")
    if _gate.recv(1) != b"+":
        raise RuntimeError("Lost test gate")
    _gate.sendall(b"committed\\n")
    return True
"""

QUERY = """
from pathlib import Path
import hug

def provider(request):
    Path("acquired").touch()
    return 2

@hug.post("/quote", provide={"_rate": provider})
def quote(weight: int, *, _rate):
    Path("called").touch()
    return _rate * weight
"""


class CallbackScopeTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)

    def serve(self, source):
        (self.root / "app.py").write_text(source)
        self.host = self.enterContext(server(self.root, "app.py", dev=True))

    def test_sync_wrapper_returning_coroutine_is_awaited_once(self):
        # No other registration can start the loop on the wrapper's behalf.
        self.serve(DECORATED)
        self.assertEqual(api_request(self.host, "/double", '{"value":"x"}')[0], 400)
        for index in (1, 2):
            status, body = api_request(self.host, "/double", '{"value":4}')
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), [8, index, index])

    def test_application_timeout_finishes_without_retry(self):
        self.serve(DECORATED)
        status, body = api_request(self.host, "/double", '{"value":-1}')
        self.assertEqual(status, 500)
        self.assertNotIn(b"application timeout", body)
        status, body = api_request(self.host, "/double", '{"value":3}')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), [6, 2, 2])

    def test_json_query_conflicts_fail_before_any_acquisition(self):
        self.serve(QUERY)
        for query, field, code in [
            ("weight=2", "weight", "duplicate_source"),
            ("%77eight=1", "weight", "duplicate_source"),
            ("other=2", "other", "unexpected_source"),
        ]:
            with self.subTest(query=query):
                status, body = api_request(self.host, "/quote?" + query, '{"weight":1}')
                self.assertEqual(status, 400)
                issue = json.loads(body)["errors"][0]
                self.assertEqual((issue["field"], issue["code"]), (field, code))
                self.assertFalse((self.root / "acquired").exists())
                self.assertFalse((self.root / "called").exists())
        self.assertEqual(api_request(self.host, "/quote", '{"weight":1}'), (200, b"2"))

    def scoped_server(self):
        self.listener = self.enterContext(socket.socket())
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.listener.settimeout(5)
        self.serve(SCOPED.replace("PORT", str(self.listener.getsockname()[1])))

    def pending(self, path, body):
        client = HTTPConnection(self.host, timeout=5)
        self.addCleanup(client.close)
        client.request("POST", path, body, {"Content-Type": "application/json"})
        gate = self.enterContext(self.listener.accept()[0])
        gate.settimeout(5)
        events = self.enterContext(gate.makefile("rb"))
        self.assertEqual(events.readline(), b"opened\n")
        return client, gate, events

    def test_disconnect_cancels_only_this_task_before_provider_exit(self):
        self.scoped_server()
        client, _, events = self.pending("/wait", '{"ticket":1}')
        self.assertEqual(events.readline(), b"waiting\n")
        other, _, sibling = self.pending("/wait", '{"ticket":2}')
        self.assertEqual(sibling.readline(), b"waiting\n")
        try:
            client.close()
            self.assertEqual(events.readline(), b"cancelled\n")
            self.assertEqual(events.readline(), b"cleaning\n")
        finally:
            # An independent request releases both the asynchronous finally
            # block and its still-live sibling, even if the assertion failed.
            self.assertEqual(api_request(self.host, "/release", "{}"), (200, b"true"))
        self.assertEqual(events.read(), b"cleaned\ntask closed\nclosed\n")
        self.assertEqual(sibling.read(), b"cleaning\ncleaned\ntask closed\nclosed\n")
        response = other.getresponse()
        self.assertEqual((response.status, response.read()), (200, b"2"))

    def test_disconnect_does_not_interrupt_synchronous_write_cleanup(self):
        self.scoped_server()
        client, gate, events = self.pending("/write", "{}")
        self.assertEqual(events.readline(), b"writing\n")
        client.close()
        gate.sendall(b"+")
        self.assertEqual(events.read(), b"committed\nclosed\n")
        self.assertEqual(api_request(self.host, "/release", "{}"), (200, b"true"))

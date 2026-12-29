"""A callback deadline can expire between blocking and async acquisition."""

import socket
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path

from test_runtime import api_request, server

APP = """
from contextlib import contextmanager
import socket
import hug

events = []


@contextmanager
def resource(request):
    with socket.create_connection(("127.0.0.1", PORT), timeout=10) as gate:
        try:
            yield gate
        finally:
            events.append("released")


def wait(gate):
    gate.sendall(b"R")
    if gate.recv(1) != b"+":
        raise RuntimeError("Missing release")


@contextmanager
def connection(request):
    with resource(request) as gate:
        wait(gate)
        yield True


def second(request):
    events.append("sync acquisition")
    return True


@hug.post("/sync", provide={"_db": connection}, timeout_ms=750)
def sync(*, _db):
    events.append("write")
    return True


@hug.post("/next", provide={"_db": connection, "_other": second}, timeout_ms=750)
def another(*, _db, _other):
    events.append("write")
    return True


@hug.post("/wrapped", provide={"_gate": resource}, timeout_ms=750)
def wrapped(*, _gate):
    wait(_gate)
    return write()


async def write():
    events.append("write")
    return True


async def account(request):
    events.append("async acquisition")
    return "operator"


@hug.post("/direct", provide={"_db": connection}, timeout_ms=750)
async def direct(*, _db):
    events.append("write")
    return True


@hug.post("/scoped", provide={"_db": connection, "_actor": account}, timeout_ms=750)
async def scoped(*, _db, _actor):
    events.append("write")
    return True


async def initial(request):
    return True


@hug.post("/mixed", provide={"_first": initial, "_db": connection, "_other": second}, timeout_ms=750)
def mixed(*, _first, _db, _other):
    events.append("write")
    return True


@hug.get("/events")
async def audit():
    return events
"""


class AsyncAdmission(unittest.TestCase):
    def exercise(self, path):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        listener = self.enterContext(socket.socket())
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        source = APP.replace("PORT", str(listener.getsockname()[1]))
        (root / "app.py").write_text(source, encoding="utf-8")
        host = self.enterContext(server(root, "app.py", dev=True))
        client = HTTPConnection(host, timeout=5)
        self.addCleanup(client.close)
        client.request("POST", path, "{}", {"Content-Type": "application/json"})
        gate = self.enterContext(listener.accept()[0])
        gate.settimeout(5)
        self.assertEqual(gate.recv(1), b"R")
        with client.getresponse() as response:
            self.assertEqual(response.status, 504)
            response.read()
        if path == "/mixed":
            # A sync acquisition after an async dependency must leave the
            # shared event loop free even while waiting past the deadline.
            self.assertEqual(api_request(host, "/events"), (200, b"[]"))
        # Send the release only after the client has received the deadline.
        gate.sendall(b"+")
        self.assertEqual(gate.recv(1), b"")
        self.assertEqual(api_request(host, "/events"), (200, b'["released"]'))

    def test_sync_handler_after_expiry(self):
        self.exercise("/sync")

    def test_later_sync_provider_after_expiry(self):
        self.exercise("/next")

    def test_sync_wrapper_returning_unstarted_coroutine_after_expiry(self):
        self.exercise("/wrapped")

    def test_async_handler_after_expiry(self):
        self.exercise("/direct")

    def test_async_acquisition_after_expiry(self):
        self.exercise("/scoped")

    def test_sync_acquisition_after_async_dependency_expires(self):
        self.exercise("/mixed")

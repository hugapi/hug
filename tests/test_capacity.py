"""Installed worker admission and in-flight write semantics (HOPE 323)."""

import json
import socket
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path

from test_runtime import api_request, server

CAPACITY = 16
APP = """
import socket
import threading
import hug

lock = threading.Lock()
started = []
committed = []

@hug.post("/write")
def write(ticket: int):
    with lock:
        started.append(ticket)
    with socket.create_connection(("127.0.0.1", PORT), timeout=30) as gate:
        gate.sendall(bytes([ticket]))
        if gate.recv(1) != b"+":
            raise RuntimeError("Test gate closed")
        with lock:
            committed.append(ticket)
        gate.sendall(b"!")
    return ticket

@hug.get("/audit")
def audit():
    with lock:
        return {"started": list(started), "committed": list(committed)}

hug.assets("/assets", directory="public")
"""


class CapacityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.listener = self.enterContext(socket.socket())
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.listener.settimeout(5)
        port = self.listener.getsockname()[1]
        (root / "app.py").write_text(APP.replace("PORT", str(port)))
        (root / "public").mkdir()
        (root / "public/site.css").write_bytes(b"body { color: navy }")
        self.host = self.enterContext(server(root, "app.py", dev=True))

    def submit(self, ticket):
        client = HTTPConnection(self.host, timeout=3)
        self.addCleanup(client.close)
        client.request(
            "POST",
            "/write",
            json.dumps({"ticket": ticket}),
            {"Content-Type": "application/json"},
        )
        return client

    def hold(self, ticket):
        # The handler acknowledges entry on a separate socket. No sleeps or
        # assumptions about how quickly the HTTP connection reaches Python.
        client = self.submit(ticket)
        gate = self.enterContext(self.listener.accept()[0])
        gate.settimeout(5)
        self.assertEqual(gate.recv(1), bytes([ticket]))
        return client, gate

    def release(self, ticket, pending):
        client, gate = pending
        gate.sendall(b"+")
        self.assertEqual(gate.recv(1), b"!")
        response = client.getresponse()
        self.assertEqual(
            (response.status, response.read()), (200, str(ticket).encode())
        )

    def refused(self, ticket):
        # The response must arrive before *any* blocked callback is released.
        response = self.submit(ticket).getresponse()
        self.assertEqual(response.status, 503)
        self.assertIn("did not start", json.loads(response.read())["error"])

    def assert_writes(self, tickets):
        status, body = api_request(self.host, "/audit")
        self.assertEqual(status, 200)
        audit = json.loads(body)
        self.assertEqual(audit["started"], list(tickets))
        self.assertEqual(audit["committed"], list(tickets))

    def test_full_worker_refuses_callbacks_but_serves_assets_and_recovers(self):
        pending = [self.hold(i) for i in range(CAPACITY)]
        self.refused(100)
        self.assertEqual(api_request(self.host, "/audit")[0], 503)
        self.assertEqual(
            api_request(self.host, "/assets/site.css"), (200, b"body { color: navy }")
        )

        self.release(0, pending[0])
        pending.append(self.hold(CAPACITY))
        self.refused(101)
        for ticket, call in enumerate(pending[1:], 1):
            self.release(ticket, call)
        self.assert_writes(range(CAPACITY + 1))

    def test_disconnect_does_not_free_a_running_slot_or_replay_a_write(self):
        pending = [self.hold(i) for i in range(CAPACITY)]
        client, gate = pending[0]
        client.close()
        self.refused(100)

        # The disconnected caller never learns the result, but the application
        # can still commit. Observe that commit independently before draining.
        gate.sendall(b"+")
        self.assertEqual(gate.recv(1), b"!")
        for ticket, call in enumerate(pending[1:], 1):
            self.release(ticket, call)
        self.release(CAPACITY, self.hold(CAPACITY))
        self.assert_writes(range(CAPACITY + 1))

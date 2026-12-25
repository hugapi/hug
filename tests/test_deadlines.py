"""Observe callback deadlines and eventual effects through independent sockets."""

import json
import socket
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path

from test_capacity import APP as WRITER
from test_capacity import CAPACITY
from test_runtime import api_request, server

APP = (
    WRITER
    + """
import asyncio
from contextlib import asynccontextmanager

acquired = []


def resource(request):
    acquired.append("sync")
    return True


@hug.post("/timed", provide={"_ready": resource}, timeout_ms=750)
def timed(ticket: int, *, _ready):
    return write(ticket)


@asynccontextmanager
async def session(request):
    acquired.append("async")
    reader, writer = await asyncio.open_connection("127.0.0.1", PORT)
    try:
        yield writer
    finally:
        writer.write(b"E")
        await writer.drain()
        if await asyncio.wait_for(reader.readexactly(1), 15) != b"+":
            raise RuntimeError("Unexpected release")
        writer.write(b"!")
        await writer.drain()
        writer.close()
        await writer.wait_closed()


@hug.get("/read", provide={"_session": session}, timeout_ms=750)
async def read(wait: bool, *, _session):
    _session.write(b"S")
    await _session.drain()
    if wait:
        try:
            await asyncio.sleep(15)
        except asyncio.CancelledError:
            _session.write(b"C")
            raise
    return "private result"


@hug.get("/acquired")
def acquisitions():
    return list(acquired)
"""
)


class Deadlines(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "public").mkdir()
        self.listener = self.enterContext(socket.socket())
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.listener.settimeout(5)
        port = self.listener.getsockname()[1]
        (root / "app.py").write_text(APP.replace("PORT", str(port)))
        self.host = self.enterContext(server(root, "app.py", dev=True))

    def gate(self, marker):
        gate = self.enterContext(self.listener.accept()[0])
        gate.settimeout(5)
        self.assertEqual(gate.recv(1), marker)
        return gate

    def client(self, path, ticket=None):
        conn = HTTPConnection(self.host, timeout=5)
        self.addCleanup(conn.close)
        if ticket is None:
            conn.request("GET", path)
        else:
            conn.request(
                "POST",
                path,
                json.dumps({"ticket": ticket}),
                {"Content-Type": "application/json"},
            )
        return conn

    def assert_timeout(self, client):
        with client.getresponse() as response:
            self.assertEqual(response.status, 504)
            self.assertEqual(response.headers.get_content_type(), "application/json")
            body = json.loads(response.read())
            self.assertEqual(set(body), {"error"})
            self.assertIn("unknown", body["error"].lower())
            self.assertNotIn("private", body["error"])

    def release(self, gate):
        gate.sendall(b"+")
        self.assertEqual(gate.recv(1), b"!")

    def audit(self, path):
        status, body = api_request(self.host, path)
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_invalid_inputs_never_acquire_providers(self):
        self.assertEqual(api_request(self.host, "/timed", '{"ticket":"bad"}')[0], 400)
        self.assertEqual(api_request(self.host, "/read?wait=bad")[0], 400)
        self.assertEqual(self.audit("/acquired"), [])

    def test_timed_out_write_retains_capacity_then_commits_once(self):
        # Block the other slots on untimed writes, then wait for independent
        # confirmation that the final callback has started before reading HTTP.
        pending = []
        for ticket in range(1, CAPACITY):
            client = self.client("/write", ticket)
            pending.append((client, self.gate(bytes([ticket]))))
        timed = self.client("/timed", 0)
        gate = self.gate(bytes([0]))
        self.assert_timeout(timed)
        self.assertEqual(api_request(self.host, "/audit")[0], 503)
        self.release(gate)
        for ticket, (client, other) in enumerate(pending, 1):
            self.release(other)
            with client.getresponse() as response:
                self.assertEqual(
                    (response.status, json.loads(response.read())), (200, ticket)
                )
        self.assertEqual(self.audit("/acquired"), ["sync"])
        self.assertEqual(
            self.audit("/audit"),
            {
                "started": [*range(1, CAPACITY), 0],
                "committed": list(range(CAPACITY)),
            },
        )

    def test_timeout_cancels_active_async_handler_then_awaits_cleanup(self):
        client = self.client("/read?wait=true")
        gate = self.gate(b"S")
        self.assert_timeout(client)
        self.assertEqual(gate.recv(1), b"C")
        self.assertEqual(gate.recv(1), b"E")
        self.release(gate)
        self.assertEqual(self.audit("/acquired"), ["async"])

    def test_timeout_during_provider_exit_preserves_cleanup(self):
        client = self.client("/read?wait=false")
        gate = self.gate(b"S")
        self.assertEqual(gate.recv(1), b"E")
        self.assert_timeout(client)
        self.release(gate)
        self.assertEqual(self.audit("/acquired"), ["async"])

    def test_fast_request_returns_only_after_cleanup(self):
        client = self.client("/read?wait=false")
        gate = self.gate(b"S")
        self.assertEqual(gate.recv(1), b"E")
        self.release(gate)
        with client.getresponse() as response:
            self.assertEqual(
                (response.status, json.loads(response.read())), (200, "private result")
            )


class DeadlineGuide(unittest.TestCase):
    def test_example(self):
        guide = Path(__file__).resolve().parents[1] / "docs/deadlines.md"
        app = guide.read_text(encoding="utf-8").split("```python\n")[1].split("```")[0]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text(app)
            with server(root, "app.py", dev=True) as host:
                self.assertEqual(api_request(host, "/quote?weight=10"), (200, b"12.5"))
                status, body = api_request(host, "/quote?weight=10&slow=true")
                self.assertEqual(status, 504)
                self.assertIn("unknown", json.loads(body)["error"])

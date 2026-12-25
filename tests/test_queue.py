"""An expired queue entry must never reach a Python write handler."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from test_capacity import APP, CAPACITY
from test_runtime import HUG, api_request


class QueueTests(unittest.TestCase):
    def test_profile_reports_expired_write_without_replaying_it(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        listener = self.enterContext(socket.socket())
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        (root / "public").mkdir()
        (root / "app.py").write_text(
            APP.replace("PORT", str(listener.getsockname()[1]))
        )
        log = root / "profile.log"
        with log.open("wb") as stderr:
            worker = subprocess.Popen(
                [HUG, "profile", "app.py"],
                cwd=root,
                stdout=subprocess.PIPE,
                stderr=stderr,
                text=True,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
            )

        def stop():
            if worker.poll() is None:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(worker.pid)], check=True
                    )
                else:
                    worker.terminate()
            worker.communicate(timeout=5)

        self.addCleanup(stop)
        lines = []
        reader = Thread(
            target=lambda: lines.append(worker.stdout.readline()), daemon=True
        )
        reader.start()
        reader.join(10)
        self.assertTrue(
            lines and lines[0].startswith("http://127.0.0.1:"), log.read_text()
        )
        host = urlsplit(lines[0].strip()).netloc
        pending = []
        for ticket in range(CAPACITY):
            client = HTTPConnection(host, timeout=5)
            self.addCleanup(client.close)
            client.request(
                "POST",
                "/write",
                json.dumps({"ticket": ticket}),
                {"Content-Type": "application/json"},
            )
            gate = self.enterContext(listener.accept()[0])
            gate.settimeout(5)
            self.assertEqual(gate.recv(1), bytes([ticket]))
            pending.append((client, gate))

        # Hold all callbacks until the queued POST has its final response.
        # That refusal is the first completed POST in the profile.
        status, _ = api_request(host, "/write", '{"ticket":100}')
        self.assertEqual(status, 503)
        for ticket, (client, gate) in enumerate(pending):
            gate.sendall(b"+")
            self.assertEqual(gate.recv(1), b"!")
            with client.getresponse() as response:
                self.assertEqual(
                    (response.status, response.read()), (200, str(ticket).encode())
                )

        status, body = api_request(host, "/audit")
        self.assertEqual(status, 200)
        tickets = list(range(CAPACITY))
        self.assertEqual(json.loads(body), {"started": tickets, "committed": tickets})
        refused = [
            line
            for line in log.read_text().splitlines()
            if "POST /write requests=1 refused=1 " in line
        ]
        self.assertEqual(len(refused), 1, log.read_text())
        self.assertIn("queue_peak=1 queue_expired=1 queue_cancelled=0", refused[0])
        self.assertIn("queue_wait[n=1 ", refused[0])

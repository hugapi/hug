"""Profile a real development process and inspect only its diagnostic output."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from test_runtime import HUG, api_request

APP = """
import asyncio
import hug

@hug.page("/home")
def home():
    return hug.heading("private-heading")

@hug.ui("/calculate")
def calculate(amount: int):
    return amount

@hug.post("/quote")
def quote(weight: float, note: str = ""):
    return "private-result"

@hug.get("/read")
def read(note: str):
    return note

@hug.post("/reserve", timeout_ms=200)
async def reserve():
    await asyncio.sleep(60)
"""


class ProfileTests(unittest.TestCase):
    def test_aggregate_registered_routes_only(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "app.py").write_text(APP)
            process = subprocess.Popen(
                [HUG, "profile", "app.py"],
                cwd=folder,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=dict(os.environ, HUG_PYTHON=sys.executable),
            )
            lines = []
            reader = Thread(
                target=lambda: lines.append(process.stdout.readline()), daemon=True
            )
            reader.start()
            try:
                reader.join(10)
                self.assertTrue(lines)
                host = urlsplit(lines[0].strip()).netloc
                self.assertEqual(
                    api_request(host, "/quote", '{"weight":"private-invalid"}')[0], 400
                )
                self.assertEqual(
                    api_request(
                        host,
                        "/quote",
                        '{"weight":2,"note":"private-input"}',
                        Authorization="private-credential",
                    ),
                    (200, b'"private-result"'),
                )
                self.assertEqual(api_request(host, "/read?note=private-query")[0], 200)
                self.assertEqual(api_request(host, "/private-path")[0], 404)
                self.assertEqual(api_request(host, "/home")[0], 200)
                self.assertEqual(api_request(host, "/calculate")[0], 200)
                self.assertEqual(api_request(host, "/reserve", "{}")[0], 504)
            finally:
                if process.poll() is None:
                    if os.name == "nt":
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                            check=True,
                        )
                    else:
                        process.terminate()
                _, log = process.communicate(timeout=5)
            self.assertNotIn("private-", log)
            for stage in (
                "discovery",
                "interpreter_and_worker",
                "import",
                "python_planning",
                "native_planning",
                "router",
            ):
                self.assertIn(f"startup {stage}=", log)
            line = next(
                line for line in log.splitlines() if "POST /quote requests=2" in line
            )
            self.assertIn(
                "active=0 peak=1 abandoned=0 deadlines=0 unknown_writes=0", line
            )
            timeout = next(
                line for line in log.splitlines() if "POST /reserve requests=1" in line
            )
            self.assertIn("deadlines=1 unknown_writes=1", timeout)
            self.assertIn("routing[n=2", line)
            for route in ("/home", "/calculate"):
                page = next(
                    row for row in log.splitlines() if f"GET {route} requests=1" in row
                )
                self.assertIn("routing[n=1", page)
                self.assertIn("render[n=1", page)
                if route == "/home":
                    self.assertIn("document[n=1", page)
            self.assertIn("binding[n=2", line)
            self.assertIn("callback[n=1", line)
            self.assertIn("admission[n=1", line)
            self.assertIn("serialization[n=1", line)
            self.assertIn("p50=", line)
            self.assertIn("GET /read requests=1", log)

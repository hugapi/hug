"""Profile a real development process and inspect only its diagnostic output."""

import json
import os
import subprocess
import sys
import tempfile
import time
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
        self.exercise(False)

    def test_export_uses_only_registered_aggregates(self):
        self.exercise(True)

    def test_existing_output_prevents_import(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "app.py").write_text('open("imported","w").close()')
            (root / "data.jsonl").write_text("keep")
            for args in (
                ["--export", "data.jsonl"],
                ["--export"],
                ["--export", "x", "y"],
                ["--export", "missing/data.jsonl"],
            ):
                proc = subprocess.run(
                    [HUG, "profile", "app.py", *args],
                    cwd=root,
                    env=dict(os.environ, HUG_PYTHON=sys.executable),
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=5,
                )
                self.assertEqual(proc.returncode, 2, proc)
                self.assertNotIn("Traceback", proc.stderr)
                self.assertFalse((root / "imported").exists())
                self.assertEqual((root / "data.jsonl").read_text(), "keep")

    def exercise(self, export):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "app.py").write_text(APP)
            output = Path(folder, "samples.jsonl")
            flags = ["--export", output.name] if export else []
            process = subprocess.Popen(
                [HUG, "profile", "app.py", *flags],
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
                if export:
                    # Windows test runners terminate forcefully. Wait for the
                    # final snapshot first, even if this host is heavily loaded.
                    for _ in range(250):
                        if output.read_bytes().count(b"\n") >= 6:
                            break
                        time.sleep(0.02)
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
            self.assertEqual(output.exists(), export)
            if export:
                if os.name == "posix":
                    self.assertEqual(output.stat().st_mode & 0o077, 0)
                contents = output.read_text(encoding="utf-8")
                self.assertNotIn("private-", contents)
                rows = [json.loads(line) for line in contents.splitlines()]
                self.assertTrue(all(r["version"] == 1 for r in rows))
                self.assertEqual(
                    {r["route"] for r in rows},
                    {"/quote", "/reserve", "/read", "/calculate", "/home"},
                )
                quotes = [r for r in rows if r["route"] == "/quote"]
                self.assertEqual([r["requests"] for r in quotes], [1, 2])
                self.assertEqual(quotes[-1]["stages"]["callback"]["n"], 1)
                self.assertIn("p50_ns", quotes[-1]["stages"]["total"])
                self.assertEqual(
                    next(r["unknown_writes"] for r in rows if r["route"] == "/reserve"),
                    1,
                )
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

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
import hug

@hug.post("/quote")
def quote(weight: float, note: str = ""):
    return "private-result"

@hug.get("/read")
def read(note: str):
    return note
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
            self.assertIn("binding[n=2", line)
            self.assertIn("callback[n=1", line)
            self.assertIn("admission[n=1", line)
            self.assertIn("serialization[n=1", line)
            self.assertIn("p50=", line)
            self.assertIn("GET /read requests=1", log)

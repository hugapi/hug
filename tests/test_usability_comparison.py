"""Rehearse the paired shipping fixtures. These checks collect no study data."""

import importlib.util
import json
import os
import re
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlencode

from test_runtime import FIXTURE, HUG, request, server

FIXTURES = Path(__file__).resolve().parents[1] / "research/usability/fixtures"


@contextmanager
def conventional_server(root):
    import uvicorn

    with patch.dict(sys.modules), patch.object(sys, "path", [str(root), *sys.path]):
        sys.modules.pop("file", None)
        app = runpy.run_path(str(root / "conventional.py"))["app"]
        worker = uvicorn.Server(uvicorn.Config(app, log_config=None, ws="none"))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            thread = Thread(target=worker.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()
            try:
                deadline = time.monotonic() + 5
                while not worker.started:
                    if not thread.is_alive() or time.monotonic() > deadline:
                        raise RuntimeError("Uvicorn did not start")
                    time.sleep(0.01)
                yield f"127.0.0.1:{sock.getsockname()[1]}"
            finally:
                worker.should_exit = True
                thread.join(5)


class ShippingComparison(unittest.TestCase):
    def test_hug(self):
        self.rehearse("registered.py")

    @unittest.skipUnless(
        all(importlib.util.find_spec(name) for name in ("fastapi", "uvicorn")),
        "optional offline comparison stack",
    )
    def test_conventional(self):
        self.rehearse("conventional.py")

    def rehearse(self, script):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        shutil.copy(FIXTURE.parents[1] / "express/file.py", root)
        shutil.copy(FIXTURES / script, root)
        native = script == "registered.py"
        cli = (
            [HUG, "run", "file.py:calculate_shipping"]
            if native
            else [sys.executable, script]
        )
        with (
            server(root, script, dev=True) if native else conventional_server(root)
        ) as host:
            self.assertIn('href="/calculator"', request(host)[2])
            for extra, expected in [
                ({}, 12.5),
                ({"speed": "standard"}, 12.5),
                ({"international": True}, 45.0),
                ({"speed": "overnight"}, None),
                ({"international": True, "speed": "express"}, 53.0),
            ]:
                with self.subTest(extra=extra):
                    args = ["10"]
                    if "international" in extra:
                        args.append("--international")
                    if "speed" in extra:
                        args.extend(["--speed", extra["speed"]])
                    result = subprocess.run(
                        [*cli, *args],
                        cwd=root,
                        check=False,
                        text=True,
                        capture_output=True,
                        timeout=10,
                        env=dict(os.environ, HUG_PYTHON=sys.executable),
                    )
                    values = {"weight": 10, **extra}
                    conn = HTTPConnection(host, timeout=5)
                    try:
                        conn.request(
                            "POST",
                            "/calculate_shipping",
                            json.dumps(values),
                            {"Content-Type": "application/json"},
                        )
                        response = conn.getresponse()
                        data = json.loads(response.read())
                    finally:
                        conn.close()
                    _, cookie, page = request(host, path="/calculator")
                    for choice in ("standard", "express"):
                        self.assertIn(choice, page)
                    if "international" in values:
                        values["international"] = "true" if native else "on"
                    values.setdefault("speed", "standard")
                    if native:
                        values["_hug_csrf"] = re.search(
                            r'name="_hug_csrf" value="([^"]+)"', page
                        )[1]
                        status, _, body = request(
                            host,
                            values,
                            path="/calculator",
                            Cookie=cookie.split(";")[0],
                        )
                    else:
                        self.assertIn('action="/quote"', page)
                        status, _, body = request(
                            host, path="/quote?" + urlencode(values)
                        )
                    if expected is None:
                        self.assertEqual(result.returncode, 2)
                        self.assertFalse(result.stdout)
                        for code, message in [
                            (response.status, str(data)),
                            (status, body),
                        ]:
                            self.assertIn(code, (400, 422))
                            self.assertIn("speed", message)
                            self.assertIn("standard", message)
                            self.assertIn("express", message)
                        self.assertNotIn("<output>", body)
                        self.assertNotIn('id="hug-result"', body)
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(float(result.stdout), expected)
                        self.assertEqual((response.status, data), (200, expected))
                        self.assertEqual(status, 200)
                        self.assertIn(f">{expected}<", body)

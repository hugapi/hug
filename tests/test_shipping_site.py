"""Rehearse the existing-script exercise in a clean installed environment."""

import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from http.client import HTTPException
from pathlib import Path

from test_runtime import FIXTURE, HUG, request, server

APP = FIXTURE.with_name("app.py")
EXPRESS = FIXTURE.parents[1] / "express/file.py"
GUIDE = FIXTURE.parents[2] / "docs/shipping-site.md"
NOTE = "Weekday pickup closes at 4 pm."
LATER = NOTE.replace("4 pm", "5 pm")


class ShippingSite(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.script = self.root / "file.py"
        self.script.write_bytes(FIXTURE.read_bytes())
        self.app = self.root / "app.py"

    def command(self, *args, code=0):
        result = subprocess.run(
            [HUG, *args],
            check=False,
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def cli(self, *options, code=0):
        return self.command("run", "calculate_shipping", "10", *options, code=code)

    def test_original_script_before_adding_the_site(self):
        self.assertEqual(self.cli().stdout.strip(), "12.5")
        self.assertEqual(self.cli("--international").stdout.strip(), "45.0")
        with server(self.root, "calculate_shipping") as host:
            for extra, expected in [({}, "12.5"), ({"international": "true"}, "45.0")]:
                status, cookie, page = request(host)
                self.assertEqual(status, 200)
                token = re.search(r'name="_hug_csrf" value="([^"]+)"', page)[1]
                fields = {"_hug_csrf": token, "weight": "10", **extra}
                status, _, result = request(host, fields, Cookie=cookie.split(";")[0])
                self.assertEqual(status, 200)
                self.assertIn(f">{expected}<", result)
        self.assertEqual(self.script.read_bytes(), FIXTURE.read_bytes())
        self.assertEqual(list(self.root.iterdir()), [self.script])

    def pages(self, host, note):
        for path, label in [("/", "Quote"), ("/packing", "Packing guide")]:
            status, _, body = request(host, path=path)
            self.assertEqual(status, 200)
            self.assertEqual(body.count(note), 1)
            self.assertNotIn(NOTE if note == LATER else LATER, body)
            self.assertIn(f'<a href="{path}" aria-current="page">{label}</a>', body)
            if path == "/":
                self.assertIn('<a href="/packing">Packing guide</a>', body)
                self.assertIn("Shipping calculator", body)
                self.assertIn(">Calculate shipping</button>", body)
            else:
                self.assertIn('<a href="/">Quote</a>', body)
                self.assertIn("box", body.lower())
                self.assertNotIn("<form", body)

    def quote(self, host, expected, **options):
        status, cookie, page = request(host)
        self.assertEqual(status, 200)
        fields = dict(
            re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
        )
        values = fields | {"weight": "10"} | options
        session = cookie.split(";")[0]
        status, _, body = request(host, values, Cookie=session)
        if expected is None:
            self.assertEqual(status, 400)
            self.assertIn('aria-invalid="true"', body)
            self.assertNotIn("<pre>", body)
        else:
            self.assertEqual(status, 303, body)
            status, _, body = request(host, Cookie=session)
            self.assertEqual(status, 200)
            self.assertIn(f"<pre>{expected}</pre>", body)

    def edit(self, host, path, contents, marker):
        temporary = self.root / "save.tmp"
        temporary.write_bytes(contents)
        for attempt in range(6):
            try:
                temporary.replace(path)
                break
            except PermissionError as error:
                if os.name != "nt" or error.winerror not in (5, 32) or attempt == 5:
                    raise
                time.sleep(0.02 * (attempt + 1))
        deadline = time.monotonic() + 10
        failed_since = None
        while time.monotonic() < deadline:
            try:
                status, _, body = request(host)
                if marker is not None and status == 200 and marker in body:
                    return
                unavailable = status == 503 and "did not run" in body
            except (OSError, HTTPException):
                unavailable = os.name == "nt"
            if marker is None:
                # A transient gap occurs on successful reloads too.
                if not unavailable:
                    failed_since = None
                elif failed_since is None:
                    failed_since = time.monotonic()
                elif time.monotonic() - failed_since >= 0.2:
                    return
            time.sleep(0.05)
        self.fail(f"Did not observe the desired revision of {path.name}")

    def test_guide_matches_the_exercised_sources(self):
        blocks = re.findall(
            r"```python\n(.*?)```", GUIDE.read_text(encoding="utf-8"), re.DOTALL
        )
        for fixture in (FIXTURE, APP, EXPRESS):
            self.assertIn(
                fixture.read_text(encoding="utf-8").strip(), [b.strip() for b in blocks]
            )

    def test_shared_message_express_and_recovery_in_one_dev_session(self):
        self.app.write_bytes(APP.read_bytes())
        self.command("check", "--strict", "app.py")
        self.assertEqual(self.app.read_bytes().count(NOTE.encode()), 1)
        revised = self.app.read_bytes().replace(NOTE.encode(), LATER.encode())
        with server(self.root, "app.py", dev=True) as host:
            self.pages(host, NOTE)
            self.quote(host, "12.5")
            self.quote(host, "45.0", international="true")
            self.edit(host, self.app, revised, LATER)
            self.pages(host, LATER)
            self.quote(host, "12.5")
            self.assertEqual(self.script.read_bytes(), FIXTURE.read_bytes())

            express = EXPRESS.read_bytes()
            self.edit(host, self.script, express, 'name="speed"')
            self.pages(host, LATER)
            self.quote(host, "12.5", speed="standard")
            options = self.command("run", "calculate_shipping", "--help").stdout
            self.assertIn("--speed {standard,express}", options)
            self.quote(host, None, speed="overnight")
            self.quote(host, "53.0", international="true", speed="express")
            bad = self.cli("--speed", "overnight", code=2)
            self.assertFalse(bad.stdout)
            self.assertIn("speed", bad.stderr)
            self.assertEqual(self.cli().stdout.strip(), "12.5")

            typo = express.replace(b"weight: float", b"weight: float[")
            self.assertNotEqual(typo, express)
            self.edit(host, self.script, typo, None)
            self.command("check", "--strict", "file.py", code=1)
            self.edit(host, self.script, express, 'name="speed"')
            self.pages(host, LATER)
            self.quote(host, "12.5", speed="standard")
            self.quote(host, "53.0", international="true", speed="express")
            result = self.cli("--international", "--speed", "express")
            self.assertEqual(result.stdout.strip(), "53.0")
            self.assertEqual(self.app.read_bytes(), revised)

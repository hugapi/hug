"""Worker resources belong to one application generation, never to a request."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from test_runtime import HUG, api_request, server

APP = """import asyncio
from pathlib import Path
from threading import current_thread
import hug
import helper

def event(name):
    with Path("events").open("a") as log:
        print(name, file=log)

@hug.lifespan
def outer():
    event("open outer")
    try:
        yield
    finally:
        event("close outer")

@hug.lifespan
async def pool():
    global loop, thread
    loop, thread = asyncio.get_running_loop(), current_thread()
    owner = asyncio.current_task()
    await asyncio.sleep(0)
    event("open pool")
    try:
        yield
    finally:
        await asyncio.sleep(0)
        if not same_loop() or asyncio.current_task() is not owner:
            event("changed lifetime context")
        event("close pool")

@hug.lifespan
def inner():
    event("open inner")
    try:
        yield
    finally:
        event("close inner")

def same_loop():
    return asyncio.get_running_loop() is loop and current_thread() is thread

@hug.get("/ready")
async def ready():
    await asyncio.sleep(0)
    event("request")
    return same_loop()

@hug.cli()
def command():
    return 42
"""

HELPER = """from pathlib import Path
import hug

@hug.lifespan
def unrelated():
    Path("unrelated").touch()
    yield
"""

OPEN = ["open outer", "open pool", "open inner"]
CLOSE = ["close inner", "close pool", "close outer"]


class LifespanTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory(prefix="hug worker ")
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        self.app = self.root / "app.py"
        self.events = self.root / "events"
        self.app.write_text(APP)
        (self.root / "helper.py").write_text(HELPER)

    def tearDown(self):
        self.assertFalse((self.root / "unrelated").exists())

    def cli(self, *args, success=True):
        result = subprocess.run(
            [HUG, *args],
            cwd=self.root,
            env=dict(os.environ, HUG_PYTHON=sys.executable),
            timeout=10,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode == 0, success, result)
        return result

    def test_reload_closes_in_reverse_on_the_owning_task(self):
        with server(self.root, "app.py", dev=True) as host:
            self.assertEqual(self.events.read_text().splitlines(), OPEN)
            for _ in range(2):
                self.assertEqual(api_request(host, "/ready"), (200, b"true"))

            # Reload rather than killing the process tree. The old generation
            # must finish cleanup before the replacement starts on every OS.
            updated = self.root / "replacement.tmp"
            updated.write_text(APP.replace('event("open outer")', 'event("reopened")'))
            updated.replace(self.app)
            deadline = time.monotonic() + 10
            expected = OPEN + ["request", "request"] + CLOSE + ["reopened", *OPEN[1:]]
            while time.monotonic() < deadline:
                if len(self.events.read_text().splitlines()) >= len(expected):
                    break
                time.sleep(0.02)
            self.assertEqual(self.events.read_text().splitlines(), expected)

    def test_profile_unwinds_only_entered_hooks_on_partial_startup(self):
        self.app.write_text(
            APP.replace(
                'event("open inner")',
                """event("starting inner")
    raise RuntimeError("cannot start inner")""",
            )
        )
        result = self.cli("profile", "app.py", success=False)
        self.assertNotIn("http://127.0.0.1:", result.stdout)
        self.assertEqual(
            self.events.read_text().splitlines(),
            ["open outer", "open pool", "starting inner", "close pool", "close outer"],
        )

    def test_invalid_hook_cannot_start_serving(self):
        for definition, message in (
            ("def invalid(value): yield", "no parameters"),
            ("def invalid(): return None", "generator"),
            ("def invalid():\n    if False: yield", "yield"),
            ("def invalid(): yield 0", "bare yield"),
            ("async def invalid(): yield 7", "bare yield"),
        ):
            with self.subTest(definition=definition):
                self.app.write_text(
                    "import hug\n@hug.get('/ready')\ndef ready(): return True\n"
                    "@hug.lifespan\n" + definition + "\n"
                )
                result = self.cli("profile", "app.py", success=False)
                self.assertNotIn("http://127.0.0.1:", result.stdout)
                self.assertIn(message, result.stderr.lower())

    def test_standalone_interfaces_do_not_enter_app_hooks(self):
        self.app.write_text(APP + "\ndef probe(): return 42\n")
        with server(self.root, "app.py:probe", api=True) as host:
            self.assertEqual(api_request(host, "/probe", "{}"), (200, b"42"))
        with server(self.root, "app.py:probe") as host:
            self.assertEqual(api_request(host, "/")[0], 200)
        self.assertFalse(self.events.exists())

    def test_only_file_execution_enters_hooks(self):
        self.cli("check", "--runtime", "app.py")
        description = self.cli("inspect", "--runtime", "app.py").stdout
        self.assertIn("Worker lifespans: 3", description)
        snapshot = self.cli("inspect", "--runtime", "app.py", "--json").stdout
        self.assertEqual(json.loads(snapshot)["lifespans"], 3)
        self.cli("run", "app.py")
        self.cli("run", "app.py", "command", "--help")
        self.assertFalse(self.events.exists())
        self.assertEqual(self.cli("run", "app.py", "command").stdout, "42\n")
        self.assertEqual(self.events.read_text().splitlines(), OPEN + CLOSE)

    def test_rate_table_guide(self):
        guide = (Path(__file__).resolve().parents[1] / "docs/lifespan.md").read_text(
            encoding="utf-8"
        )
        source = guide.split("```python\n", 1)[1].split("```", 1)[0]
        self.app.write_text(source)
        (self.root / "rates.json").write_text('{"CA": 450, "US": 125}')
        with server(self.root, "app.py", dev=True) as host:
            self.assertEqual(api_request(host, "/rate?country=CA"), (200, b"450"))

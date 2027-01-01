"""Exercise separate clients against a single durable job graph."""

import asyncio
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hug_tasks import Queue, task

import hug


class Dashboard(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = Path(__file__).resolve().parents[1] / "examples/dashboard"
        for name in ("jobs.py", "board.py", "events.py", "pyproject.toml"):
            shutil.copy(source / name, self.root / name)
        self.ids = json.loads(self.run_process(sys.executable, "-I", "jobs.py"))
        self.parent = self.ids["fetch"]
        self.job = self.ids["publish"]
        self.queue = Queue(self.root / ".hug-tasks/jobs.sqlite3")
        self.board = hug.extensions.load_application(self.root / "board.py")
        self.controls = self.board._controls()

    def run_process(self, *args):
        return subprocess.check_output(
            args, cwd=self.root, text=True, timeout=20
        ).strip()

    def test_repeat_read_avoids_writer_lock_and_rechecks_scope(self):
        scope = self.root / ".hug-tasks/scope.json"
        allowed = scope.read_bytes()
        with self.queue.transaction():
            self.assertEqual(len(self.board._controls().activity("observer")), 2)
            for value in (b"null", b"[", b"\xff", b"[" * 4096, b'["fake",{}]'):
                scope.write_bytes(value)
                self.assertEqual(self.board._controls().activity("observer"), [])
            scope.unlink()
            self.assertEqual(self.board._controls().activity("observer"), [])
            scope.write_bytes(allowed)
            self.assertEqual(len(self.board._controls().activity("observer")), 2)

    def test_event_interface_previews_exclude_other_transports(self):
        # A preview must succeed even without the imported policy module.
        (self.root / "board.py").unlink()
        http = self.run_process("hug", "serve", "events.py", "--preview")
        self.assertIn("stream /events <- events.py:events", http)
        self.assertNotIn("<- events.py:watch", http)
        mcp = self.run_process("hug", "mcp", "events.py", "--preview")
        self.assertIn("mcp watch <- events.py:watch", mcp)
        self.assertIn("mcp history <- events.py:history", mcp)
        self.assertNotIn("<- events.py:events", mcp)

    def test_revoke_open_observer_before_the_next_buffered_event(self):
        scope = self.root / ".hug-tasks/scope.json"
        stream = self.controls.follow("observer", self.parent)
        self.assertEqual(next(stream)["kind"], "queued")
        scope.write_text(json.dumps([self.job]))
        with self.assertRaises(PermissionError):
            next(stream)
        with self.assertRaises(PermissionError):
            self.controls.request("operator", "retry", self.parent)
        self.assertEqual(
            [row["id"] for row in self.controls.activity("observer")], [self.job]
        )
        scope.unlink()
        self.assertFalse(self.controls.activity("observer"))
        with self.assertRaises(PermissionError):
            self.controls.request("operator", "resume", self.job)

    def test_only_publish_row_counts(self):
        @task()
        def partition(value):
            return value

        scope = self.root / ".hug-tasks/scope.json"
        for value in (
            "private output",
            {"rows": "private"},
            {"internal": 3},
            [3],
            True,
            -1,
            None,
        ):
            job = self.queue.submit(partition, value)
            self.queue.drain()
            self.assertEqual(job.result(0), value)
            scope.write_text(json.dumps([job.id]))
            with self.subTest(value=value), self.assertRaises(PermissionError):
                self.controls.dashboard("operator", "result " + job.id)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_bounded_mcp_history(self):
        asyncio.run(self.mcp_history())

    async def mcp_history(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        self.queue.retry(self.parent)
        server = StdioServerParameters(
            command=str(Path(sys.executable).with_name("hug")),
            args=["mcp", "events.py"],
            cwd=self.root,
        )
        async with (
            asyncio.timeout(20),
            stdio_client(server) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()

            async def page(offset):
                result = await client.call_tool(
                    "history", {"job": self.parent, "offset": offset}
                )
                self.assertFalse(result.isError, result)
                self.assertNotIn("private", str(result))
                return result.structuredContent["result"]

            # A queued job with no worker must release the tool slot.
            for invalid in (-1, 999):
                bad = await client.call_tool(
                    "history", {"job": self.parent, "offset": invalid}
                )
                self.assertTrue(bad.isError)
                self.assertIn(
                    "Use zero or an offset from this job.", bad.content[0].text
                )
            first = await page(0)
            self.assertTrue(first)
            self.assertTrue(
                all(set(event) == {"offset", "kind", "fraction"} for event in first)
            )
            cursor = first[-1]["offset"]
            self.assertEqual(
                await page(cursor),
                [{"offset": cursor, "kind": "heartbeat", "fraction": None}],
            )
            self.run_process("hug", "worker", "jobs.py", "--once")
            tail = await page(cursor)
            self.assertEqual([event["kind"] for event in tail], ["running", "done"])
            self.assertEqual(await page(tail[-1]["offset"]), [])
            (self.root / ".hug-tasks/scope.json").unlink()
            denied = await client.call_tool("history", {"job": self.parent})
            self.assertTrue(denied.isError)
            self.assertNotIn(self.parent, str(denied))

    def test_scope(self):
        @task()
        def other():
            return "private"

        hidden = self.queue.submit(other)
        view = self.controls.dashboard
        self.assertEqual(view("guest"), "No visible jobs")
        self.assertNotIn(hidden.id, view("operator"))
        self.assertIn(self.job, view("observer"))
        with self.assertRaises(PermissionError):
            view("observer", "result " + self.job)
        for action in (
            "retry",
            "cancel",
            "resume",
            "logs",
            "dependencies",
            "schedule",
            "inspect",
            "result",
        ):
            with self.subTest(action=action):
                with self.assertRaises(PermissionError):
                    view("guest", f"{action} {self.job}")
                with self.assertRaises(PermissionError):
                    view("operator", f"{action} {hidden.id}")
        self.assertEqual(hidden.status(), "queued")
        self.assertIn(self.parent, view("operator", "dependencies " + self.job))
        self.assertNotIn("private", view("operator", "logs " + self.parent))
        self.assertIn("+00:00", view("operator", "schedule " + self.job))
        with self.assertRaises(ValueError):
            view("operator", "cancel")
        self.assertEqual(
            view("operator", "cancel " + self.job), "Cancellation requested"
        )
        self.assertEqual(self.queue.get(self.job)["state"], "cancelled")

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_clients(self):
        (self.root / "service.py").write_text("""import hug
from board import _controls

def identify(request):
    if request.authorization == "read-only":
        return "observer"
    if request.authorization != "synthetic":
        raise PermissionError()
    return "operator"

@hug.post("/dashboard", provide={"_actor":identify})
def dashboard(command:str,*,_actor)->str:
    return _controls().dashboard(_actor,command)
""")
        with subprocess.Popen(
            ["hug", "serve", "service.py"],
            cwd=self.root,
            stdout=subprocess.PIPE,
            text=True,
        ) as child:
            try:
                origin = child.stdout.readline().strip().rstrip("/")
                self.assertTrue(origin.startswith("http://127.0.0.1:"), origin)
                command = "retry " + self.parent
                denied = hug.use.HTTP(origin).post("/dashboard", command=command)
                self.assertIn(denied.status_code, (401, 403))
                observer = hug.use.HTTP(origin, headers={"Authorization": "read-only"})
                self.assertIn(
                    self.parent, observer.post("/dashboard", command="list").data
                )
                self.assertEqual(
                    observer.post("/dashboard", command=command).status_code, 403
                )
                self.assertEqual(self.queue.get(self.parent)["state"], "failed")
                client = hug.use.HTTP(origin, headers={"Authorization": "synthetic"})
                self.assertEqual(
                    client.post("/dashboard", command=command).data, "Retry queued"
                )
                self.run_process("hug", "worker", "jobs.py", "--once")
                asyncio.run(self.mcp_resume())
                self.run_process("hug", "worker", "jobs.py", "--once")
                self.assertEqual(
                    client.post("/dashboard", command="result " + self.job).data, "3"
                )
                activity = observer.post("/dashboard", command="activity").data
                self.assertIn(self.job + " · progress 100%", activity)
                self.assertNotIn("private", activity)
                local = json.loads(self.run_process("hug", "tasks", "activity"))
                self.assertEqual(
                    next(row["fraction"] for row in local if row["id"] == self.job), 1
                )
                history = client.post("/dashboard", command="logs " + self.job).data
                self.assertIn("progress 100%", history)
                self.assertNotIn("private", history)
                self.assertEqual(history.count(" running"), 1)
            finally:
                child.terminate()

    async def mcp_resume(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        server = StdioServerParameters(
            command=str(Path(sys.executable).with_name("hug")),
            args=["mcp", "board.py"],
            cwd=self.root,
        )
        async with (
            asyncio.timeout(20),
            stdio_client(server) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()
            self.assertEqual(
                [t.name for t in (await client.list_tools()).tools], ["board"]
            )

            async def call(command):
                result = await client.call_tool("board", {"command": command})
                self.assertFalse(result.isError, result)
                return result.structuredContent["result"]

            self.assertIn(self.job + " · progress —", await call("activity"))
            self.assertIn("fetch · done", await call("dependencies " + self.job))
            self.assertEqual(await call("resume " + self.job), "Resume queued")

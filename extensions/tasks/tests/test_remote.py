"""A client with no application or queue files uses a typed Hug HTTP service."""

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hug_tasks import Queue

SERVICE = """import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import hug
from hug_tasks import Queue, Controls
from hug_tasks.schedule import tick

root = Path(__file__).parent

@hug.effect(kind="write")
def publish(rows: int) -> int: ...

def save(rows):
    with (root / "published").open("x") as output:
        output.write("verified")
    if (root / "lost").exists():
        raise TimeoutError()
    return rows

@hug.every(3600)
@hug.task()
@hug.effects(publish)
def refresh(hold: bool = False) -> dict:
    hug.progress(.25, "private source")
    if hold:
        end = time.monotonic() + 12
        while time.monotonic() < end:
            hug.extensions.check_cancelled()
            time.sleep(.05)
        raise TimeoutError()
    with hug.handle({publish: save}):
        publish(42)
    hug.progress(1, "private output")
    return {"rows": 42, "secret": "private receipt"}

def identify(request):
    if request.authorization not in ("synthetic-reader", "synthetic-operator"):
        raise PermissionError
    return request.authorization

def controls():
    allowed = json.loads((root/"scope.json").read_text())
    queue = Queue(root / "db")
    queue.register(refresh)
    return Controls(queue, authorize=lambda actor, action, job:
        job in allowed and (actor == "synthetic-operator" or
        actor == "synthetic-reader" and action in ("list","inspect","events","schedule")),
        project_result=lambda actor,value: value["rows"])

@hug.post("/run_job", provide={"_actor":identify})
async def run_job(job:str, *, _actor) -> bool:
    claimed = await asyncio.to_thread(controls().run, _actor, job)
    if (root / "delay").exists():
        await asyncio.sleep(1.5)
    return claimed

@hug.post("/dashboard", provide={"_actor":identify})
def dashboard(command:str, *, _actor) -> str:
    return controls().dashboard(_actor, command)

@hug.post("/event_lines", provide={"_actor":identify})
def event_lines(job:str, offset:int, *, _actor) -> list[str]:
    page = controls().event_lines(_actor, job, offset=offset)
    if (root / "pause_read").exists():
        (root / "reading").touch()
        deadline = time.monotonic() + 10
        while (root / "pause_read").exists() and time.monotonic() < deadline:
            time.sleep(.05)
    if (root / "malformed").exists():
        page.append(json.dumps(dict(json.loads(page[0]), offset=2, message="private")))
    return page

if __name__ == "__main__":
    queue = Queue(root / "db")
    queue.register(refresh)
    tick(queue, datetime(2026, 1, 1, tzinfo=UTC))
    tick(queue, datetime(2026, 1, 1, 1, tzinfo=UTC))
    due = queue.list()[0]["id"]
    slow = queue.submit(refresh, True)
    hidden = queue.submit(refresh)
    (root/"scope.json").write_text(json.dumps([due,slow.id]))
    print(json.dumps([due,slow.id,hidden.id]))
"""


class NamedService(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.client = root / "client"
        self.server = root / "server"
        self.client.mkdir()
        self.server.mkdir()
        (self.server / "service.py").write_text(SERVICE)
        (self.client / "pyproject.toml").write_text(
            '[tool.hug.extensions]\nenabled=["hug-tasks"]'
        )
        (self.client / "worker.pyi").write_text(
            "def run_job(job:str)->bool: ...\ndef dashboard(command:str)->str: ...\n"
            "def event_lines(job:str, offset:int)->list[str]: ...\n"
        )
        self.due, self.slow, self.hidden = json.loads(
            subprocess.check_output(
                [sys.executable, "-I", "service.py"], cwd=self.server, timeout=10
            )
        )
        self.queue = Queue(self.server / "db")
        process = self.enterContext(
            subprocess.Popen(
                ["hug", "serve", "service.py"],
                cwd=self.server,
                stdout=subprocess.PIPE,
                text=True,
            )
        )
        self.addCleanup(process.terminate)
        origin = process.stdout.readline().strip().rstrip("/")
        self.assertTrue(origin.startswith("http://127.0.0.1:"), origin)
        config = self.client / "services.toml"
        config.write_text(
            "".join(
                f'[services.{name}]\ntransport="http"\nurl="{origin}"\ninterface="worker.pyi"\ntimeout={timeout}\n'
                for name, timeout in (("jobs", 20), ("impatient", 0.5))
            )
        )
        self.env = dict(os.environ, HUG_SERVICES=str(config))

    def tearDown(self):
        self.assertFalse((self.client / ".hug-tasks").exists())

    def call(self, *args, actor="synthetic-operator", service="jobs", error=None):
        reply = subprocess.run(
            ["hug", *args, "--service", service, "--authorization-stdin"],
            cwd=self.client,
            check=False,
            env=self.env,
            input=actor + "\n",
            capture_output=True,
            text=True,
            timeout=24,
        )
        self.assertNotIn("synthetic-", reply.stderr + reply.stdout)
        self.assertNotIn("private", reply.stderr + reply.stdout)
        self.assertEqual(reply.returncode == 0, error is None, reply)
        if error:
            self.assertIn(error, reply.stderr)
        return reply.stdout.strip()

    def test_reject_conflicting_destinations_before_claim(self):
        self.call(
            "worker", "--service", "other", "--job", self.due, error="one named service"
        )
        self.call("worker", ".", "--job", self.due, error="one remote claim")
        self.call(
            "worker",
            "--socket",
            "unused.sock",
            "--job",
            self.due,
            error="one remote claim",
        )
        self.call("tasks", "cancel", self.due, "--project", ".", error="local queue")
        self.call("tasks", "reconcile", self.due, error="local queue")
        self.call("tasks", "cancel", self.due, actor="", error="nonempty ASCII")
        self.assertEqual(self.queue.get(self.due)["state"], "queued")
        self.assertEqual(self.queue.get(self.due)["attempt"], 0)

    def test_interactive_correction(self):
        from io import StringIO
        from unittest.mock import Mock, call, patch

        from hug_tasks import cli

        remote = Mock(side_effect=["visible", ValueError("denied"), "queued"])
        answers = [
            "cancle 1",
            "cancel 1",
            "cancel " + self.due,
            "inspect " + self.due,
            "q",
        ]
        with (
            patch("sys.stdin", StringIO("\n".join(answers) + "\n")),
            patch("sys.stdin.isatty", return_value=True),
            patch.object(cli, "_operation", return_value=remote),
        ):
            cli.tasks(["--service", "jobs", "--ui"])
        self.assertEqual(
            remote.call_args_list,
            [
                call(command)
                for command in ("list", "cancel " + self.due, "inspect " + self.due)
            ],
        )

    @unittest.skipUnless(os.name == "posix", "needs PTY")
    def test_watch_in_authorized_terminal(self):
        from dashboard_pty import terminal

        self.call("tasks", "--ui", error="controlling terminal")
        with terminal(
            self.client,
            "--service",
            "jobs",
            "--authorization-stdin",
            "--interval",
            "0.15",
            env=self.env,
            credentials=f"synthetic-operator\ncancel {self.due}\n".encode(),
        ) as (send, read):
            visible = read()
            self.assertIn(self.due.encode(), visible)
            self.assertNotIn(self.hidden.encode(), visible)
            self.assertNotIn(b"synthetic", visible)
            # A dashboard session must stay bound to its initial destination.
            config = self.client / "services.toml"
            saved = config.rename(self.client / "saved.toml")
            send("watch " + self.hidden)
            self.assertIn(b"denied", read())
            send("watch " + self.due)
            read(b"#1 queued")
            send(b"\x03")
            self.assertIn(b"Stopped watching", read())
            self.assertEqual(self.queue.get(self.due)["state"], "queued")
            saved.rename(config)  # The separate worker needs its own connection.
            send("watch " + self.due + " 1")
            read(b"Watching history")
            send("cancel " + self.slow)
            self.call("worker", "--job", self.due)
            page = read()
            self.assertNotIn(b"#1 queued", page)
            self.assertIn(b"progress 25%", page)
            self.assertIn(b"progress 100%", page)
            self.assertIn(b"done", page)
            self.assertNotIn(b"private", page)
            send("result " + self.due)
            self.assertIn(b"42", read().splitlines())
            self.assertEqual(self.queue.get(self.slow)["state"], "queued")
            send("watch " + self.due + " 9999")
            failure = read()
            self.assertIn(b"watch ID OFFSET", failure)
            self.assertNotIn(b"--after", failure)
            send(b"\xff\n")
            self.assertIn(b"Use list", read())
            send("watch " + self.slow)
            read(b"#1 queued")
            (self.server / "scope.json").write_text("[]")
            self.assertIn(b"denied", read())
            send("inspect " + self.due)
            self.assertIn(b"denied", read())
        self.assertEqual(self.queue.get(self.slow)["state"], "queued")

    @unittest.skipUnless(os.name == "posix", "needs PTY")
    def test_interrupt_outstanding_read(self):
        from dashboard_pty import terminal

        with terminal(
            self.client,
            "--service",
            "jobs",
            "--authorization-stdin",
            env=self.env,
            credentials=b"synthetic-reader\n",
        ) as (send, read):
            read()
            pause = self.server / "pause_read"
            pause.touch()
            try:
                send("watch " + self.due)
                read(b"Watching history")
                deadline = time.monotonic() + 5
                while not (self.server / "reading").exists():
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.02)
                send(b"\x03")
                self.assertIn(b"Stopped watching", read())
            finally:
                pause.unlink()
            send("inspect " + self.due)
            self.assertIn(b"queued", read())

    def test_failed_write_cannot_be_claimed_again(self):
        (self.server / "lost").touch()
        self.assertEqual(self.call("worker", "--job", self.due), "true")
        self.assertIn("uncertain", self.call("tasks", "inspect", self.due))
        self.assertEqual(self.call("worker", "--job", self.due), "false")
        self.assertEqual(self.queue.get(self.due)["attempt"], 1)
        self.assertEqual((self.server / "published").read_text(), "verified")

    def test_concurrent_claim(self):
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(2) as pool:
            replies = list(
                pool.map(lambda _: self.call("worker", "--job", self.due), range(2))
            )
        self.assertEqual(sorted(replies), ["false", "true"])
        self.assertEqual(self.queue.get(self.due)["attempt"], 1)
        self.assertEqual((self.server / "published").read_text(), "verified")

    def test_lost_response(self):
        read = "synthetic-reader"
        self.assertNotIn(self.hidden, self.call("tasks", "list", actor=read))
        self.assertIn(
            "2026-01-01T02:00", self.call("tasks", "schedule", self.due, actor=read)
        )
        self.call("worker", "--job", self.due, actor=read, error="denied")
        self.call("worker", "--job", self.hidden, error="denied")
        self.call("worker", "--job", self.due, actor="synthetic-guest", error="denied")
        self.call(
            "worker", "--job", self.due, service="missing", error="named Hug service"
        )
        self.call("worker", "--job", "invalid", error="full task ID")
        self.assertEqual(self.queue.get(self.due)["attempt"], 0)
        (self.server / "delay").touch()
        self.call(
            "worker",
            "--job",
            self.due,
            service="impatient",
            error="Unknown remote outcome",
        )
        self.assertEqual((self.server / "published").read_text(), "verified")
        self.assertIn("done", self.call("tasks", "inspect", self.due))
        self.call("tasks", "result", self.due, actor=read, error="denied")
        self.assertEqual(self.call("tasks", "result", self.due), "42")
        self.assertIn("progress 100%", self.call("tasks", "logs", self.due, actor=read))
        self.assertEqual(self.queue.get(self.due)["attempt"], 1)
        self.assertEqual(self.queue.get(self.hidden)["attempt"], 0)

    def test_reject_entire_malformed_page(self):
        (self.server / "malformed").touch()
        output = self.call(
            "tasks",
            "logs",
            self.due,
            "--follow",
            error="Unexpected task event response",
        )
        self.assertEqual(output, "")

    def test_follow_and_resume(self):
        # More than one page, with interleaved rows from an invisible job.
        with self.queue.transaction() as db:
            for n in range(140):
                self.queue.event(db, self.due, "progress", n / 140)
                self.queue.event(db, self.hidden, "progress", 0.25)
        self.call("worker", "--job", self.due)
        expected = [
            dict(event, offset=i)
            for i, event in enumerate(self.queue.events(self.due), start=1)
        ]
        for offset in (0, 127, len(expected)):
            result = self.call(
                "tasks",
                "logs",
                self.due,
                "--follow",
                "--after",
                str(offset),
                "--interval",
                "1",
                actor="synthetic-reader",
            )
            self.assertEqual(
                [json.loads(line) for line in result.splitlines()], expected[offset:]
            )
        self.call(
            "tasks",
            "logs",
            self.due,
            "--follow",
            "--after",
            "999",
            error="resume with --after",
        )
        self.call(
            "tasks",
            "logs",
            self.due,
            "--follow",
            "--interval",
            "0",
            error="poll interval",
        )
        self.call("tasks", "logs", self.hidden, "--follow", error="denied")
        self.call(
            "tasks", "logs", self.due, "--follow", "--after", "-1", error="offset"
        )
        self.assertEqual(self.queue.get(self.due)["attempt"], 1)

    def test_live_follow_rechecks_scope(self):
        with (
            ThreadPoolExecutor(2) as pool,
            subprocess.Popen(
                [
                    "hug",
                    "tasks",
                    "logs",
                    self.slow,
                    "--follow",
                    "--service",
                    "jobs",
                    "--authorization-stdin",
                ],
                cwd=self.client,
                env=self.env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            ) as reader,
        ):
            try:
                reader.stdin.write("synthetic-reader\n")
                reader.stdin.close()

                def read():
                    return json.loads(pool.submit(reader.stdout.readline).result(6))

                self.assertEqual(read()["kind"], "queued")
                worker = pool.submit(self.call, "worker", "--job", self.slow)
                self.assertEqual(read()["kind"], "running")
                progress = read()
                self.assertEqual(
                    (progress["kind"], progress["fraction"]), ("progress", 0.25)
                )
                self.assertNotIn("private", str(progress))
                updated = self.server / "next.json"
                updated.write_text("[]")
                updated.replace(self.server / "scope.json")
                self.assertNotEqual(reader.wait(timeout=6), 0)
                self.assertIn("denied", reader.stderr.read())
                self.assertEqual(reader.stdout.read(), "")
                self.assertEqual(self.queue.get(self.slow)["state"], "running")
                self.assertFalse(worker.done())
            finally:
                self.queue.cancel(self.slow)
                if reader.poll() is None:
                    reader.kill()

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "requires hug[mcp-sdk]")
    def test_mcp_can_stop_following_without_cancelling_work(self):
        from mcp import ClientSession, McpError, StdioServerParameters, types
        from mcp.client.stdio import stdio_client

        (self.client / "watch.py").write_text("""import hug
from hug_tasks import follow_service

@hug.mcp()
def watch(job: str) -> int:
    service = hug.use("jobs", headers={"Authorization": "synthetic-reader"})
    offset = 0
    for event in follow_service(service.event_lines, job, interval=0.04):
        offset = event["offset"]
        if event["fraction"] is not None:
            hug.progress(event["fraction"])
    return offset

@hug.mcp()
def ready() -> bool:
    return True
""")

        async def exercise():
            progress = []
            received = asyncio.Event()

            async def record(value, total, message):
                progress.append((value, total, message))
                received.set()

            server = StdioServerParameters(
                command="hug",
                args=["mcp", "watch.py"],
                cwd=self.client,
                env={"HUG_SERVICES": self.env["HUG_SERVICES"]},
            )
            async with (
                asyncio.timeout(20),
                stdio_client(server) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                denied = await client.call_tool(
                    "watch", {"job": self.hidden}, progress_callback=record
                )
                self.assertTrue(denied.isError)
                self.assertNotIn("synthetic-", str(denied))
                self.assertEqual(progress, [])
                worker = asyncio.create_task(
                    asyncio.to_thread(self.call, "worker", "--job", self.slow)
                )
                try:
                    request_id = client._request_id
                    pending = asyncio.create_task(
                        client.call_tool(
                            "watch", {"job": self.slow}, progress_callback=record
                        )
                    )
                    await asyncio.wait_for(received.wait(), timeout=6)
                    self.assertEqual(progress, [(0.25, 1, None)])
                    await client.send_notification(
                        types.ClientNotification(
                            types.CancelledNotification(
                                params=types.CancelledNotificationParams(
                                    requestId=request_id
                                )
                            )
                        )
                    )
                    with self.assertRaises(McpError):
                        await pending
                    ready = await asyncio.wait_for(
                        client.call_tool("ready", {}), timeout=3
                    )
                    self.assertEqual(ready.structuredContent, {"result": True})
                    self.assertEqual(self.queue.get(self.slow)["state"], "running")
                finally:
                    self.queue.cancel(self.slow)
                    await worker
                self.assertFalse((self.server / "published").exists())

        asyncio.run(exercise())

    def test_progress_and_cancel(self):
        with subprocess.Popen(
            [
                "hug",
                "worker",
                "--service",
                "jobs",
                "--job",
                self.slow,
                "--authorization-stdin",
            ],
            cwd=self.client,
            env=self.env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as driver:
            try:
                driver.stdin.write("synthetic-operator\n")
                driver.stdin.close()
                end = time.monotonic() + 8
                while "progress 25%" not in self.call(
                    "tasks", "logs", self.slow, actor="synthetic-reader"
                ):
                    if time.monotonic() > end:
                        self.fail("Live progress unavailable")
                activity = self.call("tasks", "activity", actor="synthetic-reader")
                self.assertIn(self.slow + " · progress 25%", activity)
                self.assertNotIn(self.hidden, activity)
                self.assertNotIn("private", activity)
                self.call(
                    "tasks",
                    "cancel",
                    self.slow,
                    actor="synthetic-reader",
                    error="denied",
                )
                self.assertIn(
                    "Cancellation requested", self.call("tasks", "cancel", self.slow)
                )
                self.assertEqual(driver.wait(timeout=6), 0)
                self.assertEqual(driver.stdout.read().strip(), "true")
            finally:
                if driver.poll() is None:
                    driver.kill()
        self.assertIn("cancelled", self.call("tasks", "inspect", self.slow))
        self.assertFalse((self.server / "published").exists())

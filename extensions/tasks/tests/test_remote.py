"""A client with no application or queue files uses a typed Hug HTTP service."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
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
        from unittest.mock import call, patch

        from hug_tasks import cli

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
            patch.object(
                cli, "_remote", side_effect=["visible", ValueError("denied"), "queued"]
            ) as remote,
        ):
            cli.tasks(["--service", "jobs", "--ui"])
        options = remote.call_args.args[0]
        self.assertEqual(
            remote.call_args_list,
            [
                call(options, "dashboard", command)
                for command in ("list", "cancel " + self.due, "inspect " + self.due)
            ],
        )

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

"""Installed CLI behavior from disposable projects."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


class Commands(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.root / "pyproject.toml"
        self.config.write_text('[tool.hug.extensions]\nenabled=["hug-tasks"]')

    def cli(self, *args, ok=True):
        result = subprocess.run(
            ["hug", *args],
            cwd=self.root,
            check=False,
            text=True,
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(result.returncode == 0, ok, result)
        return result.stdout.strip()

    def test_runtime_directives(self):
        (self.root / "app.py").write_text("""import hug
from hug.directives import Timer

@hug.task()
def timed(n: int, hug_timer) -> int:
    assert isinstance(hug_timer, Timer)
    return n

@hug.task()
def custom(clock: Timer, n: int) -> int:
    assert isinstance(clock, Timer)
    return n
""")
        self.config.write_text(
            self.config.read_text()
            + """
[tool.hug.commands.task.custom]
args=[7]
"""
        )
        self.assertEqual(self.cli("task", "timed", "3"), "3")
        self.assertEqual(self.cli("task", "custom", "5"), "5")
        self.assertEqual(self.cli("task", "@custom"), "7")
        self.cli("task", "timed", "3", "spoof", "--enqueue", ok=False)
        self.assertEqual(len(json.loads(self.cli("tasks"))), 3)

    def test_composed_worker_and_plan(self):
        (self.root / "app.py").write_text("""from dataclasses import dataclass
from pathlib import Path
import hug

@dataclass
class Article:
    number: int

def load(article_id: int, edition: int) -> Article:
    Path("loaded").touch()
    hug.progress(0.5, "private")
    return Article(article_id * 10 + edition)

@hug.task()
@hug.inject(article=load)
def comments(article: Article) -> int:
    return article.number
""")
        self.config.write_text(
            self.config.read_text()
            + """
[tool.hug.commands.task.issue]
function="comments"
args=[4, 2]
"""
        )
        self.cli("task", "@issue", "--dry-run")
        job = self.cli("task", "comments", "4", "2", "--enqueue")
        self.assertFalse((self.root / "loaded").exists())
        self.cli("worker", ".", "--once")
        self.assertEqual(json.loads(self.cli("tasks", "inspect", job))["state"], "done")
        self.assertTrue((self.root / "loaded").exists())
        self.assertNotIn("private", self.cli("tasks", "logs", job))
        self.assertEqual(self.cli("task", "@issue"), "42")
        self.assertEqual(self.cli("task", "comments", "7", "3"), "73")
        self.cli("task", "comments", "4", ok=False)
        self.assertEqual(len(json.loads(self.cli("tasks"))), 3)

    def test_preview_policy_and_process(self):
        folder = self.root / "sub"
        folder.mkdir()
        source = folder / "app.py"
        source.write_text("""from pathlib import Path
import hug
Path("imported").touch()
@hug.task(name="twice")
def double(number:int)->int:
    return number*2
def hidden(): pass
""")
        plan = json.loads(self.cli("task", "sub/app.py:twice", "--dry-run"))
        self.assertFalse(plan["executed"])
        self.assertEqual(plan["declarations"][0]["function"], "double")
        self.assertFalse((self.root / "imported").exists())
        self.cli("task", "sub/app.py:hidden", ok=False)
        job = self.cli("task", "sub/app.py:twice", "7", "--enqueue")
        self.cli("worker", "sub", "--once")
        self.assertEqual(
            json.loads(self.cli("tasks", "inspect", job, "--project", "sub"))["state"],
            "done",
        )
        self.config.write_text('[tool.hug.extensions]\ndisabled=["Hug_Tasks"]')
        self.cli("extensions", "inspect", "hug-tasks", ok=False)
        self.cli("tasks", "list", ok=False)

    @unittest.skipUnless(os.name == "posix", "needs PTY")
    def test_interrupt_dashboard(self):
        import pty
        import select
        import signal

        for extra, eof in (
            ([], False),
            (["--service", "missing"], False),
            ([], True),
            (["--service", "missing"], True),
        ):
            master, slave = pty.openpty()
            self.addCleanup(os.close, master)
            self.addCleanup(os.close, slave)
            with subprocess.Popen(
                ["hug", "tasks", "--ui", *extra],
                cwd=self.root,
                stdin=slave,
                stdout=slave,
                stderr=slave,
            ) as proc:
                try:
                    data = b""
                    while b" > " not in data:
                        self.assertTrue(select.select([master], [], [], 10)[0], data)
                        data += os.read(master, 4096)
                    if eof:
                        os.write(master, b"\x04")
                    else:
                        proc.send_signal(signal.SIGINT)
                    self.assertEqual(proc.wait(timeout=5), 0 if eof else 130)
                    while select.select([master], [], [], 0)[0]:
                        data += os.read(master, 4096)
                    self.assertNotIn(b"Traceback", data)
                finally:
                    if proc.poll() is None:
                        proc.kill()

    @unittest.skipUnless(os.name == "posix", "needs PTY")
    def test_watch_and_return(self):
        from dashboard_pty import terminal

        (self.root / "app.py").write_text("""import hug
@hug.task()
def work():
    hug.progress(0.999, "private text")
    return "private output"
""")
        job = self.cli("task", "work", "--enqueue")
        self.cli("tasks", "--ui", "--interval", "nan", ok=False)
        with terminal(self.root, "--interval", "0.1") as (send, read):
            self.assertIn(job.encode(), read())
            send("watch 1")
            read(b"#1 queued")
            send("cancel 1")
            send(b"\x03")
            self.assertIn(b"Stopped watching", read())
            self.assertEqual(
                json.loads(self.cli("tasks", "inspect", job))["state"], "queued"
            )
            send("watch 1 -1")
            self.assertIn(b"offset", read())
            send("watch 1 1")
            read(b"Watching history")
            self.cli("worker", ".", "--once")
            output = read()
            self.assertNotIn(b"#1 queued", output)
            self.assertIn(b"#2 running", output)
            self.assertIn(b"#3 progress 99%", output)
            self.assertIn(b"#4 done", output)
            self.assertNotIn(b"private", output)

    def test_implicit(self):
        (self.root / "app.py").write_text("def double(n:int)->int: return n*2")
        self.assertEqual(self.cli("task", "double", "21"), "42")

    @unittest.skipUnless(os.name == "posix", "needs PTY")
    def test_dashboard(self):
        import pty
        import select

        (self.root / "app.py").write_text("import hug\n@hug.task()\ndef work(): pass")
        job = self.cli("task", "work", "--enqueue")
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        with subprocess.Popen(
            ["hug", "tasks", "--ui"],
            cwd=self.root,
            stdin=slave,
            stdout=slave,
            stderr=slave,
        ) as proc:
            try:
                data = b""
                while b"quit [q]" not in data:
                    self.assertTrue(select.select([master], [], [], 10)[0], data)
                    data += os.read(master, 4096)
                self.assertIn(job.encode(), data)
                os.write(master, b"cancel 1\nq\n")
                self.assertEqual(proc.wait(timeout=5), 0)
            finally:
                if proc.poll() is None:
                    proc.terminate()
        self.assertEqual(
            json.loads(self.cli("tasks", "inspect", job))["state"], "cancelled"
        )

    def test_project(self):
        self.config.write_text(
            self.config.read_text()
            + """
[tool.hug.commands.task.fetch]
function="download"
args=["private path"]
[tool.hug.commands.task.publish]
depends=["fetch"]
"""
        )
        (self.root / "app.py").write_text("""import hug
from pathlib import Path
Path("imported").touch()
@hug.task(name="download")
def load(path:str):
    Path("fetched").write_text(path)
@hug.task()
@hug.depends(load)
def publish():
    return Path("fetched").exists()
""")
        plan = self.cli("task", "@publish", "--dry-run")
        self.assertEqual(
            plan, self.cli("task", "--key", "one", "@publish", "--dry-run")
        )
        self.assertNotIn("private path", plan)
        self.assertEqual(
            [c["name"] for c in json.loads(plan)["plan"]], ["fetch", "publish"]
        )
        self.assertFalse((self.root / "imported").exists())
        self.assertFalse((self.root / ".hug-tasks").exists())
        job = self.cli("task", "@publish", "--key", "one", "--enqueue")
        self.assertFalse((self.root / "fetched").exists())
        self.cli("worker", ".", "--once", "--workers", "2")
        self.assertEqual(self.cli("task", "@publish", "--key", "one", "--enqueue"), job)
        self.assertEqual((self.root / "fetched").read_text(), "private path")
        self.assertEqual(
            [row["state"] for row in json.loads(self.cli("tasks"))], ["done", "done"]
        )
        self.config.write_text(
            self.config.read_text().replace("private path", "other path")
        )
        self.cli("task", "@publish", "--key", "one", ok=False)
        self.assertEqual(len(json.loads(self.cli("tasks"))), 2)

    def test_plan_errors(self):
        (self.root / "app.py").write_text("""import hug
@hug.task()
def first(): pass
@hug.task()
def second(required:str): pass
""")
        initial = (
            self.config.read_text()
            + """
[tool.hug.commands.task.first]
[tool.hug.commands.task.second]
depends=["first"]
"""
        )
        self.config.write_text(initial)
        self.cli("task", "@second", "--enqueue", ok=False)
        self.assertEqual(json.loads(self.cli("tasks")), [])
        self.config.write_text(
            initial.replace("task.first]", "task.first]\ndepends=['second']")
        )
        self.cli("task", "@second", "--dry-run", ok=False)
        self.cli("task", "@second", ok=False)
        self.assertEqual(json.loads(self.cli("tasks")), [])

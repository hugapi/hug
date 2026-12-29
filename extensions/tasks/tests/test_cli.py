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

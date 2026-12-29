"""Exercise generated snapshots in a shell without a usable interpreter."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class Shell(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.root / "pyproject.toml"
        self.config.write_text('[tool.hug.extensions]\nenabled=["hug-tasks"]')
        (self.root / "app.py").write_text('raise AssertionError("unexpected import")')

    def script(self, shell):
        return subprocess.check_output(
            ["hug", "extensions", "completion", shell],
            cwd=self.root,
            text=True,
            timeout=10,
        )

    def test_shells(self):
        for shell in ("bash", "zsh", "fish", "powershell"):
            script = self.script(shell)
            self.assertIn("--stdin --extensions", script)
            self.assertIn('"tasks"', script)
            self.assertNotIn("hug_tasks.cli", script)
        self.config.write_text(
            '[tool.hug.extensions]\nenabled=["hug-tasks"]\ndisabled=["hug-tasks"]'
        )
        self.assertNotIn('"tasks"', self.script("bash"))

    @unittest.skipUnless(shutil.which("bash"), "requires Bash")
    def test_bash(self):
        path = self.root / "completion.bash"
        path.write_text(self.script("bash"))

        def suggest(*args):
            return subprocess.check_output(
                [
                    "bash",
                    "--noprofile",
                    "--norc",
                    "-c",
                    """
source ./completion.bash
COMP_WORDS=(hug "$@")
COMP_CWORD=$#
_hug_hug
printf '%s\\n' "${COMPREPLY[@]}"
""",
                    "test",
                    *args,
                ],
                env=dict(os.environ, HUG_PYTHON=str(self.root / "missing")),
                cwd=self.root,
                text=True,
                timeout=10,
            ).splitlines()

        self.assertIn("tasks", suggest("ta"))
        self.assertIn("run", suggest("ru"))
        self.assertIn("retry", suggest("tasks", "re"))
        self.assertIn("--service", suggest("worker", "--se"))
        self.assertIn("--follow", suggest("tasks", "logs", "--fo"))
        self.assertIn("hug-tasks", suggest("extensions", "inspect", "hug-"))
        self.assertNotIn("retry", suggest("tasks", "--receipt", "re"))

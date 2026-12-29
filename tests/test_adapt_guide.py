"""Approve only the exact wrapper shown in the installed terminal guide."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(hasattr(os, "openpty"), "requires a terminal")
class AdaptGuide(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.hug = Path(sys.executable).with_name("hug")
        self.env = dict(os.environ, HUG_PYTHON=sys.executable)
        self.path = self.root / "math_sqrt.py"

    def interact(self, answers, status=0):
        master, slave = os.openpty()
        try:
            with subprocess.Popen(
                [self.hug, "adapt", "math.sqrt", "--guide"],
                cwd=self.root,
                env=self.env,
                stdin=slave,
                stdout=slave,
                stderr=slave,
            ) as child:
                try:
                    os.write(master, answers.encode())
                    self.assertEqual(child.wait(timeout=10), status)
                    os.set_blocking(master, False)
                    return os.read(master, 65536).decode().replace("\r", "")
                finally:
                    if child.poll() is None:
                        child.kill()
        finally:
            os.close(master)
            os.close(slave)

    def test_review_correct_and_approve(self):
        output = self.interact("edit\nunknown\n1\n\n0\n2\nsave\n")
        self.assertIn("Cannot make this draft", output)
        self.assertIn("Choose a number", output)
        self.assertLess(
            output.index("omit the DataFrame index"), output.index("Result [1]")
        )
        self.assertIn("--result text", output)
        draft = subprocess.check_output(
            [self.hug, "adapt", "math.sqrt", "--result", "text", "--preview"],
            cwd=self.root,
            env=self.env,
            text=True,
        )
        self.assertIn(draft, output)
        self.assertEqual(self.path.read_text(), draft)
        self.assertIn("already exists", self.interact("save\n", status=2))
        self.assertEqual(self.path.read_text(), draft)

    def test_cancel_writes_nothing(self):
        self.assertIn("No file written", self.interact("edit\nquit\n"))
        self.assertFalse(self.path.exists())

    def test_redirect_cannot_approve(self):
        result = subprocess.run(
            [self.hug, "adapt", "math.sqrt", "--guide"],
            cwd=self.root,
            env=self.env,
            input="save\n",
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("terminal", result.stderr)
        self.assertFalse(self.path.exists())

"""Exercise the private beta's Readline completion in a disposable terminal."""

import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from test_runtime import FIXTURE, HUG

SHELL = Path(__file__).resolve().parents[1] / "tools/beta/shell.bash"


@unittest.skipUnless(sys.platform == "linux" and shutil.which("bash"), "Linux Bash")
class BetaShell(unittest.TestCase):
    def test_interactive_shipping_without_profile_or_history_changes(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        beta = home / "beta kit"
        shipping = beta / "projects/shipping"
        shipping.mkdir(parents=True)
        shutil.copyfile(FIXTURE, shipping / "file.py")
        for profile in (".bash_profile", ".bashrc"):
            (home / profile).write_text("touch ~/profile-ran\n", encoding="utf-8")
        history = home / ".bash_history"
        history.write_text("existing\n", encoding="utf-8")
        env = {
            "PATH": f"{HUG.parent}:{os.defpath}",
            "VIRTUAL_ENV": str(HUG.parent.parent),
            "HUG_PYTHON": sys.executable,
            "HUG_BETA_HOME": str(beta),
            "HUG_BETA_VERSION": "Trial 1 (protocol 28)",
            "HOME": str(home),
            "INPUTRC": os.devnull,
            "TERM": "dumb",
        }
        terminal, slave = os.openpty()
        self.addCleanup(os.close, terminal)
        self.addCleanup(os.close, slave)

        def interact(keys=b""):
            if keys:
                os.write(terminal, keys)
            output = b""
            deadline = time.monotonic() + 10
            while not output.endswith(b"(hug beta) shipping $ "):
                wait = max(0, deadline - time.monotonic())
                if not select.select([terminal], [], [], wait)[0]:
                    self.fail(f"No interactive prompt after {keys!r}: {output!r}")
                output += os.read(terminal, 4096)
            return output

        with subprocess.Popen(
            ["bash", "--noprofile", "--rcfile", SHELL, "-i"],
            cwd=shipping,
            env=env,
            start_new_session=True,
            stdin=slave,
            stdout=slave,
            stderr=slave,
        ) as shell:
            try:
                welcome = interact()
                self.assertIn(env["HUG_BETA_VERSION"].encode(), welcome)
                self.assertIn(b"hug-guide", welcome)
                self.assertIn(b"hug docs --manual", interact(b"hug-guide\n"))
                self.assertIn(b"\r\n12.5\r\n", interact(b"hug run calc\t10\n"))
                self.assertIn(
                    b"\r\n45.0\r\n", interact(b"hug run calc\t10 --inter\t\n")
                )
                os.write(terminal, b"exit\n")
                self.assertEqual(shell.wait(timeout=5), 0)
            finally:
                if shell.poll() is None:
                    shell.kill()
        self.assertFalse((home / "profile-ran").exists())
        self.assertEqual(history.read_text(encoding="utf-8"), "existing\n")

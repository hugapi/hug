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

    def test_team_codes_are_private_to_one_deliberate_run(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        project = home / "projects/team-rehearsal"
        project.mkdir(parents=True)
        (project / "app.py").write_text("raise AssertionError")
        (project / "secrets.py").write_text("raise AssertionError")
        launch = home / "bin/hug"
        launch.parent.mkdir()
        (launch.parent / "python").symlink_to(sys.executable)
        launch.write_text("""#!/bin/bash
[[ $1 == completion ]] && exit 0
[[ $* == 'web --no-open --sign-in app.py' ]] || exit 3
[[ $WORKSHOP_KIM != "$WORKSHOP_JO" && ${#WORKSHOP_KIM} == 64 && ${#WORKSHOP_JO} == 64 ]] || exit 4
echo trial
""")
        launch.chmod(0o700)
        terminal, slave = os.openpty()
        self.addCleanup(os.close, terminal)
        self.addCleanup(os.close, slave)
        command = """
source "$1"
hug-team >codes && exit 5
hug-team extra && exit 6
hug-team || exit 7
hug-team || exit 8
[[ $WORKSHOP_KIM == inherited && ! -v WORKSHOP_JO ]] || exit 9
cd ..
hug-team && exit 10
exit 0
"""
        run = subprocess.run(
            ["bash", "--noprofile", "--norc", "-c", command, "trial", SHELL],
            cwd=project,
            check=False,
            env={
                "HUG_APP_RENDERER": "flutter",
                "HUG_BETA_HOME": str(home),
                "WORKSHOP_KIM": "inherited",
                "VIRTUAL_ENV": str(home),
                "PATH": os.defpath,
            },
            stdout=slave,
            stderr=subprocess.PIPE,
            timeout=10,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual((project / "codes").read_bytes(), b"")
        data = os.read(terminal, 8192).splitlines()
        self.assertEqual(data.count(b"trial"), 2)
        codes = [
            line.split()[1] for line in data if line.startswith((b"Kim ", b"Jo  "))
        ]
        self.assertEqual(len(set(codes)), 4)

"""A fresh session with a private controlling terminal for dashboard input."""

import os
import select
import subprocess
import sys
import time
from contextlib import contextmanager


@contextmanager
def terminal(root, *args, env=None, credentials=None):
    import pty

    master, slave = pty.openpty()
    try:
        with subprocess.Popen(
            [
                sys.executable,
                "-I",
                "-c",
                (
                    "import fcntl, os, sys, termios; "
                    "fcntl.ioctl(1, termios.TIOCSCTTY, 0); "
                    "os.execvp('hug', ['hug', 'tasks', '--ui', *sys.argv[1:]])"
                ),
                *args,
            ],
            start_new_session=True,
            cwd=root,
            env=env,
            stdin=slave if credentials is None else subprocess.PIPE,
            stdout=slave,
            stderr=slave,
        ) as proc:
            try:
                if credentials is not None:
                    proc.stdin.write(credentials)
                    proc.stdin.close()

                pending = b""

                def read(marker=b" > "):
                    nonlocal pending
                    deadline = time.monotonic() + 10
                    while marker not in pending:
                        remaining = deadline - time.monotonic()
                        if (
                            remaining <= 0
                            or not select.select([master], [], [], remaining)[0]
                        ):
                            raise AssertionError(f"Missing {marker!r} in {pending!r}")
                        pending += os.read(master, 4096)
                    block, _, pending = pending.partition(marker)
                    return block + marker

                def send(line):
                    os.write(
                        master, line.encode() + b"\n" if isinstance(line, str) else line
                    )

                yield send, read
                send("q")
                if proc.wait(timeout=5):
                    raise AssertionError("Dashboard did not quit cleanly")
            finally:
                if proc.poll() is None:
                    proc.kill()
    finally:
        os.close(master)
        os.close(slave)

"""Standalone POSIX script supervisor. Run isolated, without site or Hug imports."""

import os
import select
import signal
import subprocess
import sys


def _watch(pid):
    # Keep the leader unreaped until after killpg to prevent PID reuse.
    if hasattr(os, "waitid"):
        while not select.select([0], [], [], 0.01)[0]:
            if os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
                return
        return

    # Older macOS Python builds expose kqueue but lack waitid. Watch
    # both child exit and host disconnect without consuming either.
    with select.kqueue() as queue:
        events = [
            select.kevent(0, filter=select.KQ_FILTER_READ, flags=select.KQ_EV_ADD),
            select.kevent(
                pid,
                filter=select.KQ_FILTER_PROC,
                flags=select.KQ_EV_ADD,
                fflags=select.KQ_NOTE_EXIT,
            ),
        ]
        try:
            queue.control(events, 1)
        except ProcessLookupError:
            # A fast child may have exited before registration.
            pass


def main(argument):
    # Only the host holds the writer. A closed pipe means cancellation or
    # host death, including during startup. The script cannot read this pipe.
    if select.select([0], [], [], 0)[0]:
        return 1
    child = subprocess.Popen(
        [sys.executable, "--", argument],
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        _watch(child.pid)
    finally:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            # Darwin reports EPERM for a group containing only zombies.
            # Reap only after killpg and reject a failure on a live leader.
            if sys.platform != "darwin" or child.poll() is None:
                raise
        status = child.wait()
    return status if status >= 0 else 128 - status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

"""Standalone POSIX script supervisor. Run isolated, without site or Hug imports."""

import contextlib
import os
import select
import signal
import subprocess
import sys


def _watch(pid):
    # Keep the leader unreaped until after killpg to prevent PID reuse.
    if not hasattr(select, "kqueue"):
        while not select.select([0], [], [], 0.01)[0]:
            if os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
                return
        return

    # Darwin can report stopped children even with WEXITED. Watch
    # only exits and host disconnects on all kqueue platforms.
    with contextlib.closing(select.kqueue()) as queue:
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
            # NOTE_EXIT may precede the point at which wait can reap it.
            if sys.platform != "darwin":
                raise
            child.wait(timeout=1)
        status = child.wait()
    return status if status >= 0 else 128 - status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

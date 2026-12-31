"""Standalone POSIX script supervisor. Run isolated, without site or Hug imports."""

import os
import select
import signal
import subprocess
import sys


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
        while not select.select([0], [], [], 0.01)[0]:
            # Keep the group leader unreaped until after the group kill so
            # its process ID cannot be reused for an unrelated process.
            if os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
                break
    finally:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        status = child.wait()
    return status if status >= 0 else 128 - status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

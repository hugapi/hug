"""Launch the isolated wheel with a real PTY. Run from a separate pyte environment."""

import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path
from statistics import median, quantiles

import pyte


def trial(python, destination):
    with tempfile.TemporaryDirectory() as directory:
        source = Path(__file__).resolve().parents[2] / "examples/composed_calculator"
        shutil.copytree(source, directory, dirs_exist_ok=True)
        master, slave = os.openpty()
        before = termios.tcgetattr(slave)
        termios.tcsetwinsize(slave, (16, 40))
        screen = pyte.Screen(40, 16)
        stream = pyte.ByteStream(screen)

        def wait(predicate):
            deadline = time.monotonic() + 8
            while not predicate():
                left = deadline - time.monotonic()
                if left <= 0 or not select.select([master], [], [], left)[0]:
                    raise AssertionError("\n".join(screen.display))
                stream.feed(os.read(master, 65536))

        def send(data):
            os.write(master, data)

        def capture():
            (destination / f"{screen.columns}x{screen.lines}.txt").write_text(
                "\n".join(s.rstrip() for s in screen.display) + "\n"
            )

        def display(value):
            return screen.display[2].strip("│ ") == value

        start = time.monotonic()
        with subprocess.Popen(
            [python.with_name("hug"), "tui", "--page", "/", "app.py"],
            cwd=directory,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
            env={
                "HOME": directory,
                "HUG_PYTHON": str(python),
                "TERM": "xterm-256color",
                "LC_ALL": "C.UTF-8",
                "NO_COLOR": "1",
            },
        ) as process:
            try:
                wait(lambda: "Tab Move" in screen.display[-1])
                print("startup ms", round((time.monotonic() - start) * 1000, 2))
                send(b"12+3=")
                wait(lambda: display("15"))
                capture()
                send(b"\x1b[200~999\r\x1b[201~")
                send(b"+1=")
                wait(lambda: display("16"))
                send(b"c")
                wait(lambda: display("0"))
                send(b"\x1b[<0;5;6M\x1b[<0;5;6m")
                wait(lambda: display("7"))
                for width, height in [(80, 24), (120, 32)]:
                    screen.resize(height, width)
                    termios.tcsetwinsize(slave, (height, width))
                    os.killpg(process.pid, signal.SIGWINCH)
                    wait(
                        lambda: (
                            "Tab Move" in screen.display[-1]
                            and ">7<" in screen.display[5]
                        )
                    )
                    capture()
                times = []
                for i in range(60):
                    key = b"c" if i % 2 == 0 else b"7"
                    start = time.monotonic()
                    send(key)
                    wait(lambda key=key: display("0" if key == b"c" else "7"))
                    times.append((time.monotonic() - start) * 1000)
                print(
                    "p50/p95 ms",
                    round(median(times), 3),
                    round(quantiles(times, n=100)[94], 3),
                )
                while select.select([master], [], [], 0.05)[0]:
                    os.read(master, 65536)
                assert not select.select([master], [], [], 1)[0]
                send(b"q")
                assert process.wait(5) == 0
                assert termios.tcgetattr(slave) == before
                print(
                    "fast keys, paste suppression, mouse, live resize, idle and restoration passed"
                )
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                os.close(master)
                os.close(slave)


if __name__ == "__main__":
    output = Path(sys.argv[2])
    output.mkdir(parents=True, exist_ok=True)
    trial(Path(sys.argv[1]).absolute(), output)

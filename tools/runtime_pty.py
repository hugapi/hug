"""Linux terminal acceptance with real curses and disposable consumer sources."""

import os
import select
import signal
import subprocess
import termios
import time
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def interact(command, directory, expected, keys, outcome):
    master, slave = os.openpty()
    try:
        termios.tcsetwinsize(slave, (32, 100))
        before = termios.tcgetattr(slave)
        with subprocess.Popen(
            command,
            cwd=directory,
            env={"TERM": "xterm-256color", "LC_ALL": "C.UTF-8", "HOME": str(directory)},
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
        ) as process:

            def receive(needle):
                output = b""
                deadline = time.monotonic() + 8
                while needle not in output:
                    if not select.select([master], [], [], 0.2)[0]:
                        if process.poll() is not None or time.monotonic() > deadline:
                            raise AssertionError((needle, output[-900:]))
                        continue
                    output += os.read(master, 16384)

            try:
                receive(expected)
                termios.tcsetwinsize(slave, (28, 90))
                process.send_signal(signal.SIGWINCH)
                os.write(master, keys)
                receive(outcome)
                os.write(master, b"q")
                assert process.wait(timeout=5) == 0
                assert termios.tcgetattr(slave) == before
            finally:
                if process.poll() is None:
                    process.kill()
    finally:
        os.close(master)
        os.close(slave)


def exercise(python, directory):
    for example, view, expected, keys, outcome in [
        ("composed_calculator", "classic", b"Calculator", b"6*7=", b"42"),
        ("household_dial", "home", b"Choose a ritual", b"\t\n", b"00:00"),
    ]:
        source = EXAMPLES / example
        app = (
            (source / "app.py")
            .read_text()
            .replace("from hug import ui", "from hug_tui import ui")
            .replace("import hug\n", "import hug_tui as hug\n")
        )
        if example == "composed_calculator":
            functions = (
                (source / "arithmetic.py")
                .read_text()
                .replace("import hug", "import hug_tui as hug")
            )
            (directory / "arithmetic.py").write_text(
                "\n".join(
                    line
                    for line in functions.splitlines()
                    if not line.startswith("@hug.")
                )
            )
        (directory / "app.py").write_text(
            app + f"\nfrom hug_tui import run\nraise SystemExit(run({view}))\n"
        )
        interact([python, "app.py"], directory, expected, keys, outcome)
    configured = """from hug_tui import Options, configure, run, ui
@configure(Options(title="Configured"))
@ui.page("/", state=list)
def page(items):
    return ui.column(ui.display("Changed" if items else "Start"),ui.button("Go",items.append,1,key="go"))
run(ui.session(page))
"""
    interact(
        [python, "-I", "-c", configured], directory, b"Configured", b"\n", b"Changed"
    )

"""Build, move and reopen Household Clock offline on a private Fedora desktop.

Run with system Python (GI and AT-SPI), tmux, Bubblewrap and the private
desktop prerequisites in flutter/native_smoke.py. Supply an installed sender's
hug executable, clean runtime tree, Hug wheel and Flutter wheel.
"""

import argparse
import runpy
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def recipient(folder, scratch=None):
    # Same kernel and system libraries. No host applications, Python executable,
    # development sources, home directory or external network.
    command = ["bwrap", "--unshare-net", "--symlink", "usr/lib64", "/lib64"]
    for path in (
        "/usr/lib64",
        "/usr/lib/locale/C.utf8",
        "/usr/share",
        "/etc/fonts",
        "/etc/localtime",
        "/bin/sh",
        "/usr/bin/dirname",
    ):
        command.extend(["--ro-bind", path, path])
    command.extend(["--tmpfs", "/tmp", "--dev", "/dev", "--proc", "/proc"])
    if scratch:
        # isolate() already cleared the environment. Keep its private display.
        command.extend(["--bind", scratch, scratch])
    else:
        command.append("--clearenv")
        for key, value in {
            "PATH": "/usr/bin:/bin",
            "HOME": "/tmp",
            "TERM": "xterm-256color",
            "LC_ALL": "C.UTF-8",
        }.items():
            command.extend(["--setenv", key, value])
    location = "/" + folder.name
    return [
        *command,
        "--chdir",
        "/tmp",
        "--bind",
        folder,
        location,
        location + "/launch",
    ]


def terminal(folder, *, reopen=False):
    # Drive the delivered launcher through a real terminal outside the app.
    command = ["tmux", "-f", "/dev/null", "-S", folder.parent / "mux"]

    def mux(*args):
        return subprocess.check_output([*command, *args], text=True, timeout=5)

    def send(keys):
        mux("send-keys", *keys.split())

    def expect(text):
        deadline = time.monotonic() + 10
        while True:
            screen = mux("capture-pane", "-p")
            if text in screen:
                return
            if time.monotonic() > deadline:
                raise AssertionError((text, screen))
            time.sleep(0.05)

    start = time.monotonic()
    mux("new-session", "-d", "-x", "100", "-y", "32", *recipient(folder), "tui")
    try:
        expect("Household Clock")
        print("Terminal visible ms", round(1000 * (time.monotonic() - start)))
        if reopen:
            send("2")
            expect("Cabinet")
            expect("Checked")
            print("Terminal reopened the checked correction")
        else:
            send("4 Tab Enter Paint Enter Tab Enter ml Enter Tab Tab Tab Enter")
            expect("Activity saved")
            send("1 Tab Enter Enter Enter")
            expect("Paint · #1")
            send("Tab Tab Tab Enter 120 Enter Tab Tab Enter")
            expect("Logged")
            print("Terminal logged 120 ml")
        send("q")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if subprocess.run(
                [*command, "has-session"], check=False, stderr=subprocess.DEVNULL
            ).returncode:
                return
            time.sleep(0.05)
        raise AssertionError("Terminal did not quit")
    finally:
        subprocess.run(
            [*command, "kill-server"], check=False, stderr=subprocess.DEVNULL
        )


def desktop(folder, *, reopen):
    native = runpy.run_path(str(ROOT / "flutter/native_smoke.py"))
    with tempfile.TemporaryDirectory() as scratch, ExitStack() as stack:
        native["isolate"](scratch, stack, width=1280, height=900)
        start = time.monotonic()
        stack.enter_context(native["running"](*recipient(folder, scratch), "ui"))
        controls = native["controls"]("org.hugapi.hug_flutter")

        def expect(text):
            native["wait"](
                lambda: any(
                    text in (node.get_name() or "") for node in controls.nodes()
                ),
                text,
            )

        expect("Household Clock")
        print("Desktop visible ms", round(1000 * (time.monotonic() - start)))
        controls.tap("button", "Journal")
        if not reopen:
            expect("Quantity\n120\nUnit\nml")
            controls.tap("button", "Edit entry 2")
            controls.enter("Quantity", "-10")
            controls.tap("button", "Correct")
            expect("Enter a non-negative amount in ml")
            expect("Entry\n2\nRevision\n1")
            controls.enter("Quantity", "150")
            controls.enter("Note", "Cabinet")
            controls.tap("button", "Review (required)")
            controls.tap("button", "Checked")
            controls.tap("button", "Correct")
        expect("Entry\n2\nRevision\n2")
        expect("Cabinet\nReview\nChecked")
        controls.tap("button", "Timeline")
        controls.tap("button", "Review · Timeline")
        controls.tap("button", "Checked")
        controls.tap("button", "Apply filters")
        expect("Paint\nLogs\n1\nAmount\n150\nUnit\nml")
        print("Confirmed one checked entry, 150 ml")


def check(args):
    with tempfile.TemporaryDirectory() as work:
        destination = Path(work) / "New Clock"
        subprocess.run(
            [
                args.hug,
                "build",
                "app.py",
                "--standalone",
                "--runtime",
                args.runtime,
                "--wheel",
                args.core,
                "--wheel",
                args.flutter,
                "--output",
                destination,
                "--capability",
                "Write local demo.sqlite3",
            ],
            cwd=ROOT / "examples/household_clock",
            check=True,
        )
        print(
            "Fresh regular file bytes",
            sum(
                path.stat().st_size
                for path in destination.rglob("*")
                if not path.is_symlink() and path.is_file()
            ),
        )
        terminal(destination)
        for index, location in enumerate(("My Clock", "Moved again")):
            destination = destination.rename(Path(work) / location)
            subprocess.run(
                [
                    sys.executable,
                    "-IB",
                    __file__,
                    "--desktop",
                    destination,
                    *(["--reopen"] if index else []),
                ],
                check=True,
                timeout=45,
            )
        terminal(destination, reopen=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--desktop", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--reopen", action="store_true", help=argparse.SUPPRESS)
    for name in ("hug", "runtime", "core", "flutter"):
        parser.add_argument(name, type=lambda p: Path(p).absolute(), nargs="?")

    options = parser.parse_args()
    if options.desktop:
        desktop(options.desktop, reopen=options.reopen)
    elif all(vars(options)[name] for name in ("hug", "runtime", "core", "flutter")):
        check(options)
    else:
        parser.error("Provide HUG RUNTIME CORE_WHEEL FLUTTER_WHEEL")

"""Build, move and reopen Household Clock offline on a private Fedora desktop.

Run with system Python (GI and AT-SPI), supplying an installed sender's hug
executable, clean runtime tree, Hug wheel and Flutter wheel. The session
rehearsal creates only fictional data under the new temporary directory.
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


def desktop(folder):
    native = runpy.run_path(str(ROOT / "flutter/native_smoke.py"))
    with tempfile.TemporaryDirectory(dir=Path.home()) as scratch, ExitStack() as stack:
        native["isolate"](scratch, stack)
        # Keep the private compositor and GTK libraries. Exclude host executables,
        # Python environments, development sources and the external network.
        command = ["bwrap", "--unshare-net", "--symlink", "usr/lib64", "/lib64"]
        for path in (
            "/usr/lib64",
            "/usr/share",
            "/etc/fonts",
            "/etc/localtime",
            "/bin/sh",
            "/usr/bin/dirname",
        ):
            command.extend(["--ro-bind", path, path])
        command.extend(
            [
                "--tmpfs",
                "/tmp",
                "--dev",
                "/dev",
                "--proc",
                "/proc",
                "--bind",
                scratch,
                scratch,
                "--bind",
                folder,
                "/My Clock",
                "/My Clock/launch",
                "ui",
            ]
        )
        start = time.monotonic()
        stack.enter_context(native["running"](*command))
        controls = native["controls"]("org.hugapi.hug_flutter")

        def visible(text):
            return any(text in (node.get_name() or "") for node in controls.nodes())

        native["wait"](lambda: visible("Household Clock"), "Clock did not open")
        print("Visible ms", round(1000 * (time.monotonic() - start)))
        controls.tap("button", "Timeline")
        native["wait"](
            lambda: visible("Glaze\nLogs\n5\nAmount\n480\nUnit\nml"),
            "Check the five terminal entries",
        )
        print("Confirmed five Glaze entries, 480 ml")


def check(args):
    with tempfile.TemporaryDirectory() as work:
        destination = Path(work) / "sender"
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
            ],
            cwd=ROOT / "examples/household_clock",
            check=True,
        )
        folder = destination.rename(Path(work) / "New location")
        subprocess.run(
            [
                folder / "runtime/bin/python",
                "-IB",
                ROOT / "tests/test_tui_application.py",
                "clock",
            ],
            cwd=folder / "app",
            check=True,
            timeout=30,
        )
        for _ in range(2):
            # Each registry and compositor has its own isolated process environment.
            subprocess.run(
                [sys.executable, "-IB", __file__, "--desktop", folder],
                check=True,
                timeout=45,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--desktop", type=Path, help=argparse.SUPPRESS)
    for name in ("hug", "runtime", "core", "flutter"):
        parser.add_argument(name, type=lambda p: Path(p).absolute(), nargs="?")

    options = parser.parse_args()
    if options.desktop:
        desktop(options.desktop)
    elif all(vars(options)[name] for name in ("hug", "runtime", "core", "flutter")):
        check(options)
    else:
        parser.error("Provide HUG RUNTIME CORE_WHEEL FLUTTER_WHEEL")

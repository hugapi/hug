"""Check two trusted instrumented Linux bundles in a private KWin compositor."""

import argparse
import os
import secrets
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / name) for name in ("flutter", "tools", ".github/scripts")]
from check_surface_linux import without_python
from native_smoke import isolate, running
from surface_hosts import BOARD, ready, retained


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("builds", type=Path, help="Parent of build1 and build2")
    args = parser.parse_args()
    dest = args.builds.absolute()
    with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
        scratch = Path(d)
        isolate(scratch, stack)
        os.environ["TMPDIR"] = d
        prefix = without_python(d)
        installation = scratch / "Canvas"
        data = scratch / ".local/share" / BOARD
        for index, number in enumerate([1, 2, 1]):
            src = scratch / str(number)
            if index < 2:
                src.mkdir()
                subprocess.run(
                    [
                        "tar",
                        "xzf",
                        dest / f"build{number}/canvas-{number}.tar.gz",
                        "-C",
                        src,
                    ],
                    check=True,
                )
                action = ["install"]
            else:
                action = ["switch", "1"]
            subprocess.run(
                [*prefix, src / "install.sh", installation, *action], check=True
            )
            if index:
                retained(data)
            signal = secrets.token_hex(16)
            os.environ["HUG_CANVAS_TRIAL"] = signal
            with running(*prefix, installation / "current/canvas") as proc:
                ready([data], signal, index, timeout=20)
                time.sleep(0.5)
                if proc.poll() is not None:
                    raise RuntimeError("Canvas closed before capture")
                subprocess.run(
                    [
                        "spectacle",
                        "-b",
                        "-n",
                        "-f",
                        "-o",
                        dest / f"canvas-ready{index}.png",
                    ],
                    check=True,
                    timeout=15,
                )
            retained(data, first=index == 0)
            print(
                "Stage",
                index,
                "verified",
                data.with_name("ready-" + signal).read_text(),
            )


if __name__ == "__main__":
    main()

"""Exercise an installed sender and a relocated offline Linux recipient."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def check(runtime, wheel):
    hug = Path(sys.executable).with_name("hug")
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        sender = work / "sender"
        sender.mkdir()
        (sender / "sample.py").write_text(
            "from pathlib import Path\n"
            'Path("imported").touch()\n'
            "def greet(name: str):\n"
            '    return Path("prefix.csv").read_text() + name\n'
        )
        (sender / "prefix.csv").write_text("Hello ")
        (sender / "private.txt").write_text("excluded")
        output = work / "delivery"
        subprocess.run(
            [
                hug,
                "build",
                "sample.py:greet",
                "--include",
                "prefix.csv",
                "--standalone",
                "--runtime",
                runtime,
                "--wheel",
                wheel,
                "--output",
                output,
            ],
            cwd=sender,
            check=True,
        )
        assert not (sender / "imported").exists()
        shutil.rmtree(sender)
        moved = output.rename(work / "New location")
        assert not (moved / "app/imported").exists()
        assert not (moved / "app/private.txt").exists()
        # Fedora x86-64. Expose libc and the shell utilities, no host Python
        # executable, home directory, checkout, or external network.
        recipient = [
            "bwrap",
            "--unshare-net",
            "--clearenv",
            "--setenv",
            "PATH",
            "/bin",
            "--ro-bind",
            "/usr/lib64",
            "/usr/lib64",
            "--symlink",
            "usr/lib64",
            "/lib64",
            "--ro-bind",
            "/bin/sh",
            "/bin/sh",
            "--ro-bind",
            "/usr/bin/dirname",
            "/bin/dirname",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--tmpfs",
            "/tmp",
            "--bind",
            moved,
            "/New location",
            "/New location/launch",
            "run",
        ]
        times = []
        for name in ("Ada", "Robin"):
            start = time.monotonic()
            result = subprocess.check_output([*recipient, name], text=True, timeout=20)
            times.append(round(1000 * (time.monotonic() - start), 1))
            assert result.strip() == "Hello " + name, result
        assert (moved / "app/imported").exists()
        size = sum(
            p.stat().st_size
            for p in moved.rglob("*")
            if p.is_file() and not p.is_symlink()
        )
        print(json.dumps({"launch_ms": times, "bytes": size}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("wheel", type=Path)
    args = parser.parse_args()
    check(args.runtime.resolve(), args.wheel.resolve())

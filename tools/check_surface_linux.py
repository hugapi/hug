"""Exercise two trusted Linux archives in a private compositor and empty HOME."""

import argparse
import os
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "flutter"))
from native_smoke import isolate, running


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archives", nargs=2, type=Path)
    args = parser.parse_args()
    archives = [p.resolve(strict=True) for p in args.archives]
    with tempfile.TemporaryDirectory() as d, ExitStack() as stack:
        scratch = Path(d)
        isolate(scratch, stack)
        os.environ["TMPDIR"] = d
        os.environ["WAYLAND_DEBUG"] = "client"
        root = scratch / "Installed Canvas"
        data = scratch / ".local/share/hug/canvas/trip.json"
        fixture = '[{"title":"Retained","detail":"Trial","x":5,"y":10}]'
        for number in [1, 2, 1]:
            folder = scratch / f"v{number}"
            if not folder.exists():
                folder.mkdir()
                subprocess.run(
                    ["tar", "-xzf", archives[number - 1], "-C", folder], check=True
                )
                action = ["install"]
            else:
                action = ["switch", "1"]
            subprocess.run([folder / "install.sh", root, *action], check=True)
            assert os.readlink(root / "current") == str(number)
            with running(root / "current/canvas") as child:
                time.sleep(3)
                assert child.poll() is None
                assert data.parent.is_dir()
                mapped = Path(f"/proc/{child.pid}/maps").read_text()
                assert "libflutter_linux_gtk" in mapped and "libpython" not in mapped
            if not data.exists() and number == 1 and action == ["install"]:
                data.write_text(fixture)
            assert data.read_text() == fixture
            print("Passed", number, action)


if __name__ == "__main__":
    main()

"""Select a private renderer before importing any application or editor."""

import os
import sys
from pathlib import Path


def main(args):
    root = Path(__file__).resolve().parent
    command, *options = args
    if command == "design":
        script = root / "studio/launch.py"
        if options[:2] == ["--web", "--flutter"]:
            options = ["--flutter", "--web", *options[2:]]
    elif command in ("ui", "web"):
        script = root / "app/runtime.py"
        if "--web" in options:
            sys.exit("Use hug web --flutter for the browser.")
        if command == "web":
            options.insert(1, "--web")
    else:
        sys.exit("Choose ui, web or design.")
    if options[:1] != ["--flutter"] or not script.is_file():
        sys.exit("Flutter preview unavailable. Check start status.")
    os.execv(sys.executable, [sys.executable, "-IB", str(script), *options[1:]])


if __name__ == "__main__":
    main(sys.argv[1:])

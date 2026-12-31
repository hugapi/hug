"""Run the native Hug launcher installed for this Python environment."""

import os
import sys
import sysconfig
from pathlib import Path


def main():
    binary = Path(sysconfig.get_path("scripts")) / (
        "hug.exe" if os.name == "nt" else "hug"
    )
    if not binary.is_file():
        sys.exit(
            "Missing Hug launcher. Install the Hug wheel in this Python environment."
        )
    # Never pick up another environment's hug from PATH.
    os.environ.setdefault("HUG_PYTHON", sys.executable)
    os.execv(binary, [str(binary), *sys.argv[1:]])


if __name__ == "__main__":
    main()

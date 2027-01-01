"""Build hug, hug-cli and hug-dev, which install together, into one folder.

    python tools/build_hug.py wheelhouse

The build frontend creates an environment for each, unless --no-isolation is
passed on. Everything after the folder goes to python -m build.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build(folder, *options):
    # The two pure packages are quick, and hug-dev needs both to install.
    for source in (ROOT / "packages/core", ROOT / "packages/cli", ROOT):
        pure = ["--wheel"] if source != ROOT else []
        subprocess.run(
            [sys.executable, "-m", "build", *pure, *options, "-o", folder, source],
            check=True,
        )


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    build(Path(sys.argv[1]).resolve(), *sys.argv[2:])

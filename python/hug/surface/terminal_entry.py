"""Standalone bootstrap copied next to app.py in a terminal release."""

import os
import runpy
import shutil
import tempfile
from pathlib import Path


def main():
    bundle = Path(__file__).resolve().parent
    identifier, version = (bundle / ".surface").read_text().splitlines()
    home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    if not home.is_absolute():
        raise SystemExit("Set XDG_DATA_HOME to an absolute private directory.")
    base = home / "hug" / "terminal" / identifier
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = base / version
    if not data.exists():
        # Publish the entire initial set together. Never reseed individual files.
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            fresh = Path(tmp) / "initial"
            shutil.copytree(bundle / "seeds", fresh)
            try:
                fresh.rename(data)
            except OSError:
                if not data.is_dir():
                    raise
    os.chdir(data)
    runpy.run_path(str(bundle / "app.py"), run_name="__main__")


if __name__ == "__main__":
    main()

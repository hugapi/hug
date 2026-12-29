"""Standalone bootstrap copied next to app.py in a terminal release."""

import os
import runpy
import shutil
import stat
import tempfile
from pathlib import Path


def check_directory(path, forbidden):
    info = path.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & forbidden
    ):
        raise SystemExit(
            f"Expected a private directory at {path}. Check ownership, links and permissions before restarting."
        )


def main():
    bundle = Path(__file__).resolve().parent
    identifier, version = (bundle / ".surface").read_text().splitlines()
    home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    if not home.is_absolute():
        raise SystemExit("Set XDG_DATA_HOME to an absolute private directory.")
    base = home / "hug" / "terminal" / identifier
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    check_directory(base, 0o022)
    data = base / version
    if not data.exists():
        # Publish the entire initial set together. Never reseed individual files.
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            fresh = Path(tmp) / "initial"
            fresh.mkdir(mode=0o700)
            for seed in (bundle / "seeds").iterdir():
                # Installer permissions apply only to public template data.
                dest = fresh / seed.name
                shutil.copyfile(seed, dest)
                dest.chmod(0o600)
            try:
                fresh.rename(data)
            except OSError:
                if not data.is_dir():
                    raise
    check_directory(data, 0o077)
    os.chdir(data)
    runpy.run_path(str(bundle / "app.py"), run_name="__main__")


if __name__ == "__main__":
    main()

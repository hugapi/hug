"""Identify the installed core and the actual launcher, independent of install paths."""

import hashlib
import sys
from importlib.metadata import distribution
from pathlib import Path

PARTS = {
    "hug": "hug",
    "hug-cli": "_hug_cli",
    "hug-storage": "_hug_storage",
    "hug-tui": "_hug_tui",
    "hug-dev": "_hug_dev",
}


def identity(launcher):
    dist = distribution("hug")
    files = {}
    # hug-dev and the packages that it needs make one build. Each owns one folder.
    for name, folder in PARTS.items():
        part = distribution(name)
        if part.version != dist.version:
            raise SystemExit(f"{name} {part.version} needs the same version of hug.")
        files |= {
            item.as_posix(): Path(part.locate_file(item))
            for item in part.files or ()
            if item.parts[0] == folder and "__pycache__" not in item.parts
        }
        if f"{folder}/__init__.py" not in files:
            raise SystemExit(f"Cannot identify Hug. Install the complete {name} wheel.")
    files["launcher"] = launcher
    digest = hashlib.sha256()
    for name, path in sorted(files.items()):
        with path.open("rb") as stream:
            digest.update(
                name.encode() + b"\0" + hashlib.file_digest(stream, "sha256").digest()
            )
    return f"hug {dist.version} sha256 {digest.hexdigest()}"


if __name__ == "__main__":
    print(identity(Path(sys.argv[1])))

"""Identify the installed core and the actual launcher, independent of install paths."""

import hashlib
import sys
from importlib.metadata import distribution
from pathlib import Path


def identity(launcher):
    dist = distribution("hug")
    files = {
        item.as_posix(): Path(dist.locate_file(item))
        for item in dist.files or ()
        if item.parts[0] == "hug" and "__pycache__" not in item.parts
    }
    if "hug/__init__.py" not in files:
        raise SystemExit("Cannot identify Hug. Install the complete core wheel.")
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

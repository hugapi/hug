"""Prepare the blank offline exercise from one trusted development wheel."""

import argparse
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path
from zipfile import BadZipFile, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools"))
from check_wheel import verify_payload


def prepare(wheel, destination):
    """Verify the exact bytes going into the kit. Never run participant code."""
    if destination.suffix != ".zip":
        raise ValueError("Choose a new .zip destination.")
    if not re.fullmatch(r"hug-[a-zA-Z0-9_.-]+\.whl", wheel.name):
        raise ValueError("Choose one trusted Hug wheel from this build.")
    data = wheel.read_bytes()
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / wheel.name
        copy.write_bytes(data)
        verify_payload(copy)

    guide = (HERE / "quickstart.md").read_bytes()
    # Leave tasks, scores, local paths and future edits with the facilitator.
    with ZipFile(destination, "x") as archive:
        # unzip honors POSIX modes. ZipInfo's file default leaves a
        # directory unreadable by name even for its owner.
        project = ZipInfo("project/")
        project.create_system = 3
        project.external_attr = (0o40700 << 16) | 0x10
        archive.writestr(project, b"")
        archive.writestr(ZipInfo("quickstart.md"), guide)
        archive.writestr(ZipInfo("wheelhouse/" + wheel.name), data)
    return {
        "wheel": wheel.name,
        "wheel_sha256": hashlib.sha256(data).hexdigest(),
        "quickstart_sha256": hashlib.sha256(guide).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.wheel, args.destination), indent=2))
    except (OSError, ValueError, BadZipFile) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

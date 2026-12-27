"""Refresh a private Flutter beta's launch scripts. Default to checking only."""

import argparse
import fcntl
import hashlib
import os
import re
import runpy
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = runpy.run_path(str(HERE / "launcher.py"))
# be2eac09 and the same deployed launcher with the usage print unwrapped.
# Install start first so a new shell never calls an unsupported command.
BEFORE = {
    "start": {
        "13a2322ce0fd495910b8af2705b02fe4b5103f9b3c10381bdeedb0875dcea0d0",
        "48a6795e35725c1857421f3b5ce052593a13b689a7ed6093914595c7535ea97b",
    },
    "shell.bash": {"3719f01528c7f93df8b7d472edbd13a0e9cee5c81a5f80b3c3477319310e6521"},
}


def script(path):
    info = TOOLS["regular"](path).stat()
    if info.st_uid != os.getuid() or info.st_nlink != 1:
        raise ValueError(f"Expected an owned, unlinked file: {path.name}")
    return path.read_bytes()


def plan(home, restore):
    changes = []
    for name, hashes in BEFORE.items():
        path = home / name
        source = HERE / ("launcher.py" if name == "start" else name)
        latest = TOOLS["regular"](source).read_bytes()
        original = script(path)
        if original != latest and hashlib.sha256(original).hexdigest() not in hashes:
            raise ValueError(f"Keep the customized {name}. Review changes manually.")
        backup = home / (name + ".before-hug-try")
        prior = None
        if backup.exists() or backup.is_symlink():
            prior = TOOLS["regular"](backup).read_bytes()
            if hashlib.sha256(prior).hexdigest() not in hashes or original not in (
                latest,
                prior,
            ):
                raise ValueError(f"Unexpected backup: {backup.name}")
        if restore and original == latest and prior is None:
            raise ValueError(f"No checked backup for {name}.")
        desired = prior if restore else latest
        if desired is not None and original != desired:
            changes.append((path, original, desired, backup if prior is None else None))
    return changes[::-1] if restore else changes


def write(path, data, mode):
    with path.open("xb") as stream:
        stream.write(data)
        os.fchmod(stream.fileno(), mode)
        stream.flush()
        os.fsync(stream.fileno())


def install(path, original, desired, backup):
    with tempfile.TemporaryDirectory(dir=path.parent) as temporary:
        pending = Path(temporary) / path.name
        if backup is not None:
            # Publish complete bytes without replacing any existing backup.
            saved = Path(temporary) / backup.name
            write(saved, original, 0o600)
            os.link(saved, backup)
        write(pending, desired, 0o700 if path.name == "start" else 0o600)
        if script(path) != original:
            raise ValueError(f"{path.name} changed during review. Check again.")
        os.replace(pending, path)


def refresh(home, action="check"):
    if action not in ("check", "apply", "restore"):
        raise ValueError("Choose check, apply or restore.")
    TOOLS["check_home"](home)
    with TOOLS["regular"](home / "switch.lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        slot = TOOLS["read"](home / "active.json")["current"]
        if not re.fullmatch("pair-[a-zA-Z0-9_-]+", slot):
            raise ValueError("Invalid active installation.")
        version = home / "versions" / slot
        if version.is_symlink():
            raise ValueError("Expected a local version directory.")
        receipt = TOOLS["read"](version / "pair.json")
        TOOLS["validate"](receipt)
        if not TOOLS["packaged_flutter"](receipt):
            raise ValueError("Expected an active Flutter beta.")
        changes = plan(home, action == "restore")
        if action != "check":
            for change in changes:
                install(*change)
        return [path.name for path, *_ in changes]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Back up and update scripts")
    mode.add_argument("--restore", action="store_true", help="Restore checked scripts")
    args = parser.parse_args()
    action = "apply" if args.apply else "restore" if args.restore else "check"
    try:
        names = refresh(args.home.absolute(), action)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(action, ", ".join(names) if names else "no changes")

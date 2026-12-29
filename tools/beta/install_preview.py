"""Stage a private renderer with the exact tested runtime. Preserve every old slot."""

import argparse
import fcntl
import hashlib
import json
import os
import runpy
import shutil
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1] / "flutter"
LAUNCHER = HERE / "launcher.py"
OLD = "b6364eebb6a7bd117e6aa8182ebcc0ef34a1e15c081926f93cbcf9acfe748d4f"
FIRST_PREVIEW = "e02740c2a71e5926efa4093ec707812651e5f1fb8356c77c19a4fc319d01b331"
BACKUPS = {
    OLD: "start.before-flutter",
    FIRST_PREVIEW: "start.before-paired-flutter",
    "ca6ab19bcc4084c4098ea5b5e3cc0e0f4a3c87724257a89f6524c6b04e72b6a7": "start.before-aws-sdk",
}
TOOLS = runpy.run_path(str(LAUNCHER))
digest = TOOLS["digest"]
read = TOOLS["read"]
replace = TOOLS["replace"]


def copy_tree(source, dest):
    if source.is_symlink() or any(
        path.is_symlink() or not (path.is_file() or path.is_dir())
        for path in source.rglob("*")
    ):
        raise ValueError("Use an ordinary local build directory.")
    shutil.copytree(source, dest)


def selection(home, pending):
    if pending is not None:
        data = TOOLS["regular"](home / "next.json").read_bytes()
        report = json.loads(data)
        TOOLS["validate"](report, standalone=True)
        if (
            hashlib.sha256(data).hexdigest() != pending
            or json.dumps(report, indent=2).encode() != data
        ):
            raise ValueError("Supply the tested digest of the staged next.json.")
        return home / f"flutter-{pending}.json", pending

    active = read(home / "active.json")["current"]
    slot = home / "versions" / active
    if (
        Path(active).name != active
        or not active.startswith("pair-")
        or slot.is_symlink()
    ):
        raise ValueError("Invalid slot")
    report = read(slot / "pair.json")
    TOOLS["validate"](report, standalone=True)
    if (
        report["declared_commits"]["core"] != "2ee3b78254dc9fde2637f3b61b3874c1e60f5f5e"
        or report["declared_commits"]["studio"]
        != "ec223895f3ab8b89040f9c8e017dcd8f91104fc3"
    ):
        raise ValueError("Preview requires the tested large-project beta pair.")
    return home / "flutter.json", digest(slot / "pair.json")


def stage(home, studio, expected, pending):
    destination, pair = selection(home, pending)
    start = home / "start"
    current = digest(start)
    if current in BACKUPS and not expected:
        raise ValueError(
            "Rehearse on a disposable installation and provide --verified-sha256."
        )
    if current not in BACKUPS and current != digest(LAUNCHER):
        raise ValueError("The launcher changed. Keep the existing installation.")
    with tempfile.TemporaryDirectory(dir=home) as scratch:
        bundle = Path(scratch) / "client"
        bundle.mkdir()
        for file in ("dispatch.py", "preview.bash"):
            shutil.copyfile(HERE / file, bundle / file)
        app = bundle / "app"
        app.mkdir()
        shutil.copyfile(APP / "runtime.py", app / "runtime.py")
        for suffix in ("web", "linux/x64/release/bundle"):
            copy_tree(APP / "build" / suffix, app / "build" / suffix)
        copy_tree(studio, bundle / "studio")
        for file in (
            "app/build/web/index.html",
            "app/build/linux/x64/release/bundle/hug_flutter",
            "studio/launch.py",
            "studio/web_host.py",
            "studio/linux/hug_studio_flutter",
            "studio/web/index.html",
        ):
            TOOLS["regular"](bundle / file)
        for program in (
            "app/build/linux/x64/release/bundle/hug_flutter",
            "studio/linux/hug_studio_flutter",
        ):
            if not os.access(bundle / program, os.X_OK):
                raise ValueError(
                    "Build both executable desktop clients before staging."
                )
        manifest = {
            str(p.relative_to(bundle)): digest(p)
            for p in sorted(bundle.rglob("*"))
            if p.is_file()
        }
        manifest_path = bundle / "manifest.json"
        replace(manifest_path, manifest)
        sha = digest(manifest_path)
        if expected and expected != sha:
            raise ValueError("Renderer files differ from the tested bundle.")
        name = "flutter-" + sha[:16]
        final = home / name
        if final.exists() or final.is_symlink():
            if (
                final.is_symlink()
                or digest(final / "manifest.json") != sha
                or any(
                    digest(final / path) != value for path, value in manifest.items()
                )
            ):
                raise ValueError(
                    "Installed preview changed. Keep the previous selection."
                )
        else:
            os.rename(bundle, final)
        if current in BACKUPS:
            backup = home / BACKUPS[current]
            if not backup.exists():
                os.link(start, backup)
            if digest(backup) != current:
                raise ValueError("Cannot verify previous launcher.")
            updated = Path(scratch) / "start"
            shutil.copyfile(LAUNCHER, updated)
            updated.chmod(0o700)
            os.replace(updated, start)
        replace(destination, {"bundle": name, "pair": pair, "manifest": sha})
        print(name, sha)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    parser.add_argument("studio", type=Path)
    parser.add_argument("--verified-sha256")
    parser.add_argument(
        "--next-sha256",
        help="Stage for this exact SHA-256 of next.json before running start update.",
    )
    args = parser.parse_args()
    os.umask(0o077)
    if not (APP / "runtime.py").is_file() or not (APP / "build/web").is_dir():
        parser.error(
            "Run tools/build_flutter.sh in the framework checkout before staging."
        )
    home = args.home.absolute()
    TOOLS["check_home"](home)
    lock_path = home / "switch.lock"
    if lock_path.is_symlink() or (lock_path.exists() and not lock_path.is_file()):
        parser.error("Use an ordinary beta lock file.")
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stage(home, args.studio, args.verified_sha256, args.next_sha256)


if __name__ == "__main__":
    main()

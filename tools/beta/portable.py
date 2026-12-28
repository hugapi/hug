"""Install an extracted, trusted Linux Flutter beta kit without network access.

    python3.12 -IB tools/beta/portable.py . [--home ~/Projects/hug-beta]

The kit contains verified.json, wheelhouse/ (including the pinned source
archive), the beta scripts, seed examples and optionally qp/. Verify the
kit itself before running scripts from it. Wheel checks verify consistency.
"""

import argparse
import importlib.util
import os
import platform
import runpy
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def check_libc():
    try:
        version = os.confstr("CS_GNU_LIBC_VERSION") or ""
    except (OSError, ValueError):
        version = ""
    name, _, number = version.partition(" ")
    parts = number.split(".")[:2]
    if (
        name != "glibc"
        or len(parts) != 2
        or not all(part.isdecimal() for part in parts)
        or tuple(map(int, parts)) < (2, 39)
    ):
        raise ValueError(
            f"These Linux binaries require glibc 2.39 or newer. Detected {version or 'unknown libc'}. "
            "Use a compatible system or rebuild the wheels on your laptop."
        )


def interpreter():
    if (
        sys.platform != "linux"
        or platform.machine() != "x86_64"
        or sys.implementation.name != "cpython"
        or sys.version_info[:2] != (3, 12)
    ):
        raise ValueError("Use CPython 3.12 on Linux x86-64 with this kit.")
    if not all(importlib.util.find_spec(name) for name in ("venv", "ensurepip")):
        raise ValueError("Install venv and ensurepip for Python 3.12 before retrying.")
    path = str(Path(sys.executable).resolve(strict=True))
    if any(c.isspace() for c in path) or len(os.fsencode(path)) > 240:
        raise ValueError("Choose a shorter Python interpreter path without spaces.")
    return path


def install(bundle, home):
    python = interpreter()
    check_libc()
    tools = runpy.run_path(str(HERE / "launcher.py"))
    home = home.expanduser().absolute()
    bundle = bundle.expanduser().absolute()
    manifest = bundle / "verified.json"
    wheels = bundle / "wheelhouse"
    report = tools["read"](manifest)
    tools["validate"](report)
    sample = tools["sample_archive"](report)
    if not sample:
        raise ValueError("Use a verified Flutter kit with its workshop source archive.")

    # Only bind the interpreter when creating a new installation. Never run
    # customized code at an existing destination on behalf of the installer.
    launcher = home / "start"
    _, body = (HERE / "launcher.py").read_bytes().split(b"\n", 1)
    expected = os.fsencode(f"#!{python} -I\n") + body
    fresh = not home.exists()
    tools["check_home"](home, init=fresh)
    if fresh:
        home.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    else:
        for name, source in (
            ("start", expected),
            ("smoke.py", (HERE / "smoke.py").read_bytes()),
            ("shell.bash", (HERE / "shell.bash").read_bytes()),
        ):
            if tools["regular"](home / name).read_bytes() != source:
                raise ValueError(
                    f"Preserving different {name}. Choose another --home or review the launcher."
                )
        if (home / "projects").is_symlink() or not (home / "projects").is_dir():
            raise ValueError("Use a beta home with a local projects directory.")

    subprocess.run(
        [
            python,
            "-IB",
            HERE / "stage.py",
            *(["--init"] if fresh else []),
            "--sample-archive",
            wheels / sample[0],
            *(["--aws-sdk", wheels] if "aws_sdk" in report else []),
            *(["--mcp-sdk", wheels] if "mcp_sdk" in report else []),
            home,
            manifest,
            wheels,
        ],
        check=True,
    )
    if fresh and launcher.read_bytes() != expected:
        launcher.write_bytes(expected)
    subprocess.run([launcher, "update"], check=True)
    subprocess.run([launcher, "status"], check=True)
    qp = bundle / "qp"
    if qp.exists():
        runpy.run_path(str(HERE / "portable_qp.py"))["install"](home, qp)
        launcher = home / "start-quickpython"
    print(f"Open {launcher} in a new terminal.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--home", type=Path, default=Path.home() / "Projects/hug-beta")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        install(args.bundle, args.home)
    except (
        ValueError,
        TypeError,
        OSError,
        KeyError,
        subprocess.CalledProcessError,
    ) as exc:
        parser.exit(1, f"Could not install the private beta. {exc}\n")


if __name__ == "__main__":
    main()

"""Stage a trusted, locally verified private trial report with optional pinned AWS and MCP SDKs."""

import argparse
import os
import runpy
import shutil
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", action="store_true")
    parser.add_argument(
        "--sample-archive",
        type=Path,
        help="Stage the matching checked source archive for offline hug-try projects",
    )
    parser.add_argument(
        "--aws-sdk",
        type=Path,
        help="Include the pinned SDK from this offline wheelhouse",
    )
    parser.add_argument(
        "--mcp-sdk",
        type=Path,
        help="Include the pinned MCP SDK and dependencies from this offline wheelhouse",
    )
    for name in ("home", "report", "wheelhouse"):
        parser.add_argument(name, type=Path)
    parser.add_argument("qt", type=Path, nargs="?")
    args = parser.parse_args()
    os.umask(0o077)
    launcher = runpy.run_path(str(HERE / "launcher.py"))
    report = launcher["read"](args.report)
    if args.aws_sdk is not None:
        report.setdefault("aws_sdk", launcher["AWS_SDK"])
    elif "aws_sdk" in report:
        parser.error("Supply the pinned SDK wheelhouse with --aws-sdk.")
    if args.mcp_sdk is not None:
        report.setdefault("mcp_sdk", launcher["MCP_SDK"])
    elif "mcp_sdk" in report:
        parser.error("Supply the pinned SDK wheelhouse with --mcp-sdk.")
    sources = {}
    for name, sha in launcher["validate"](report).items():
        directory = args.wheelhouse if name.startswith("hug") else args.qt
        if name in launcher["AWS_SDK"]:
            directory = args.aws_sdk
        elif name in launcher["MCP_SDK"]:
            directory = args.mcp_sdk
        if directory is None:
            parser.error("The previous preview requires a Qt wheelhouse.")
        source = directory / name
        # Maintainer wheelhouses may link to a local artifact cache.
        if launcher["digest"](source.resolve(strict=True)) != sha:
            parser.error(f"Checksum mismatch for {name}")
        sources[source] = sha
    # The archive is optional. No older pair depends on having examples.
    samples = launcher["sample_archive"](report)
    if samples:
        name, sha = samples
        source = args.sample_archive or args.wheelhouse / name
        if args.sample_archive is not None or source.exists():
            if (
                source.name != name
                or launcher["digest"](source.resolve(strict=True)) != sha
            ):
                parser.error("Expected the matching verified source archive.")
            sources[source] = sha
    elif args.sample_archive is not None:
        parser.error("This pair has no pinned Flutter source archive.")
    home = args.home
    try:
        launcher["check_home"](home, init=args.init)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    if args.init:
        home.mkdir(mode=0o700)
        (home / "versions").mkdir()
        (home / "packages").mkdir()
        for name in ("shell.bash", "smoke.py", "launcher.py"):
            shutil.copyfile(
                HERE / name, home / ("start" if name == "launcher.py" else name)
            )
        (home / "start").chmod(0o700)
        runpy.run_path(str(HERE / "samples.py"))["seed"](
            home, HERE.parents[1] / "examples"
        )
    elif (home / "start").is_symlink() or not (home / "start").is_file():
        parser.error("Choose an initialized private beta directory.")
    for source, sha in sources.items():
        parent = home / "packages" / sha
        parent.mkdir(exist_ok=True)
        if parent.is_symlink():
            parser.error("Refusing a linked wheel directory.")
        path = parent / source.name
        if path.is_symlink():
            parser.error("Refusing a linked wheel file.")
        if path.is_file() and launcher["digest"](path) == sha:
            continue
        with tempfile.TemporaryDirectory(dir=parent) as scratch:
            copy = Path(scratch) / source.name
            shutil.copyfile(source, copy)
            if launcher["digest"](copy) != sha:
                parser.error(f"Source changed during staging of {source.name}")
            os.replace(copy, path)
    launcher["replace"](home / "next.json", report)
    print("Staged", launcher["describe"](report))


if __name__ == "__main__":
    main()

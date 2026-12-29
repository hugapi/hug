"""Stage tracked client sources and build the Linux wheel via its sdist."""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
INPUTS = (
    "flutter/BUILD.md",
    "flutter/analysis_options.yaml",
    "flutter/lib",
    "flutter/linux",
    "flutter/web",
    "flutter/test",
    "flutter/pubspec.lock",
    "flutter/pubspec.yaml",
    "flutter/runtime.py",
    "flutter/.metadata",
    "LICENSE",
    "tools/check_wheel.py",
    "tools/check_extension_boundaries.py",
    "tools/build_flutter.sh",
    "tools/build_flutter_wheel.py",
)


def stage(folder):
    files = subprocess.check_output(["git", "ls-files", "-z", "--", *INPUTS], cwd=ROOT)
    for raw in files.split(b"\0")[:-1]:
        name = raw.decode()
        source = ROOT / name
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"Expected a regular source file at {name}")
        (folder / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(source, folder / name)
    shutil.copyfile(HERE / "flutter_backend.py", folder / "tools/flutter_backend.py")
    shutil.copyfile(HERE / "pyproject.toml.in", folder / "pyproject.toml")
    shutil.copyfile(folder / "flutter/BUILD.md", folder / "README.md")
    (folder / "MANIFEST.in").write_text(
        "graft flutter\ngraft tools\nglobal-exclude *.pyc\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--sdist", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        stage(Path(directory))
        subprocess.run(
            [
                sys.executable,
                "-IB",
                "-m",
                "build",
                "--no-isolation",
                *(["--sdist"] if args.sdist else []),
                "-o",
                args.out.resolve(),
                directory,
            ],
            check=True,
        )

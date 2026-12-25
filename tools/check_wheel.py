"""Install a local wheel offline, test from a clean directory and verify removal."""

import argparse
import os
import subprocess
import sys
import tempfile
import time
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check(wheel: Path):
    with zipfile.ZipFile(wheel) as archive:
        installed_size = sum(item.file_size for item in archive.infolist())
        if len(archive.namelist()) != len(set(archive.namelist())):
            raise ValueError("Duplicate wheel members")
    print(f"{wheel.name}: {wheel.stat().st_size:,} bytes, {installed_size:,} unpacked")

    with tempfile.TemporaryDirectory(prefix="hug wheel ") as work:
        directory = Path(work) / "test environment"
        venv.EnvBuilder(with_pip=False).create(directory)
        scripts = directory / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        hug = scripts / ("hug.exe" if os.name == "nt" else "hug")
        # A wheel install may only use local files. Keep the compiler off PATH.
        env = dict(os.environ, PATH=str(scripts), VIRTUAL_ENV=str(directory))
        env.pop("PYTHONPATH", None)

        def run(*args):
            subprocess.run(args, check=True, cwd=work, env=env, timeout=60)

        pip = (
            sys.executable,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "--no-cache-dir",
            "--python",
            python,
        )
        install = (*pip, "install", "--no-index", "--only-binary=:all:", wheel)
        start = time.perf_counter()
        run(*install)
        print(f"Offline install: {(time.perf_counter() - start) * 1000:.1f} ms")
        run(python, "-I", ROOT / "tests/test_packaging.py", "-v")
        run(*install, "--upgrade", "--force-reinstall")
        run(python, "-I", ROOT / "tests/test_packaging.py", "-v")
        run(*pip, "uninstall", "-y", "hug")
        if hug.exists():
            raise RuntimeError("Uninstall left the executable on PATH")
        run(
            python,
            "-I",
            "-c",
            "import importlib.util; assert importlib.util.find_spec('hug') is None",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "wheel", type=Path, help="Wheel file or directory containing one Hug 3 wheel"
    )
    path = parser.parse_args().wheel.resolve()
    if path.is_dir():
        wheels = list(path.glob("hug-3*.whl"))
        if len(wheels) != 1:
            parser.error(
                f"Expected exactly one Hug 3 wheel in {path}, found {len(wheels)}"
            )
        path = wheels[0]
    check(path)

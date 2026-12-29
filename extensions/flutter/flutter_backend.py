"""Build a release wheel from the locked Flutter sources included in this sdist."""

import runpy
import subprocess
from pathlib import Path

from setuptools.build_meta import build_sdist

__all__ = ["build_sdist", "build_wheel"]


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    root = Path(__file__).resolve().parents[1]
    subprocess.run(["bash", "tools/build_flutter.sh", "all"], cwd=root, check=True)
    builder = runpy.run_path(str(root / "tools/build_flutter_wheel.py"))
    return builder["build"](Path(wheel_directory)).name

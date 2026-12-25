"""Tag the macOS wheel for the staged editor, including under universal Python."""

import runpy
import sys
from pathlib import Path

from setuptools import setup
from setuptools.command.bdist_wheel import bdist_wheel


class MacOSWheel(bdist_wheel):
    def get_tag(self):
        from wheel.macosx_libfile import extract_macosx_min_system_version

        python, abi, platform = super().get_tag()
        binary = Path(self.bdist_dir) / self.data_dir / "scripts" / "hug-designer"
        checker = Path(__file__).resolve().parents[1] / "tools/check_wheel.py"
        # The optional package ships only one native artifact.
        native_tag = runpy.run_path(str(checker))["macos_platform"]
        platform = native_tag(platform, binary, binary)
        # wheel only scans .so and .dylib files. Read the standalone
        # executable too, especially for arm64 on a universal interpreter.
        minimum = extract_macosx_min_system_version(str(binary))
        if minimum is None:
            raise ValueError("Missing editor deployment target.")
        _, major, minor, arch = platform.split("_", 3)
        version = max((int(major), int(minor)), minimum[:2])
        return (
            python,
            abi,
            f"macosx_{version[0]}_{0 if version[0] > 10 else version[1]}_{arch}",
        )


setup(cmdclass={"bdist_wheel": MacOSWheel} if sys.platform == "darwin" else {})

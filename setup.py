"""Tag a macOS wheel for its compiled binaries, even under universal Python."""

import runpy
import sys
from pathlib import Path

from setuptools import setup
from setuptools.command.bdist_wheel import bdist_wheel


class MacOSWheel(bdist_wheel):
    def get_tag(self):
        python, abi, platform = super().get_tag()
        # setuptools has staged both files by the time it writes the wheel.
        # Keep the deployment target it derived from the compiled extension.
        root = Path(self.bdist_dir)
        (native,) = (root / "hug").glob("_native.*.so")
        binary = root / self.data_dir / "scripts" / "hug"
        checker = Path(__file__).resolve().parent / "tools/check_wheel.py"
        platform_tag = runpy.run_path(str(checker))["macos_platform"]
        return python, abi, platform_tag(platform, native, binary)


setup(cmdclass={"bdist_wheel": MacOSWheel} if sys.platform == "darwin" else {})

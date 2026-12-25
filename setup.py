"""Build both native files without local source prefixes and check macOS tags."""

import json
import os
import runpy
import sys
from pathlib import Path

from setuptools import setup
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools_rust import build_rust

ROOT = Path(__file__).resolve().parent
checker = runpy.run_path(str(ROOT / "tools/check_wheel.py"))


class NativeBuild(build_rust):
    def run_for_extension(self, ext):
        extra = checker["rust_path_flags"](ROOT, os.environ)
        key = "CARGO_ENCODED_RUSTFLAGS"
        explicit = {key, "RUSTFLAGS", "CARGO_BUILD_RUSTFLAGS"}.intersection(os.environ)
        configured = (
            None if explicit else checker["configured_rustflags"](ROOT, os.environ)
        )
        if not explicit and not isinstance(configured, str):
            # Merge with Cargo's config instead of hiding configured flags.
            config = "build.rustflags=" + json.dumps(extra, ensure_ascii=False)
            previous = ext.args
            ext.args += ("--config", config)
            try:
                return super().run_for_extension(ext)
            finally:
                ext.args = previous
        previous = os.environ.get(key)
        os.environ[key] = checker["encoded_rustflags"](os.environ, extra, configured)
        try:
            return super().run_for_extension(ext)
        finally:
            if previous is None:
                del os.environ[key]
            else:
                os.environ[key] = previous


class MacOSWheel(bdist_wheel):
    def get_tag(self):
        python, abi, platform = super().get_tag()
        # setuptools has staged both files by the time it writes the wheel.
        # Keep the deployment target it derived from the compiled extension.
        root = Path(self.bdist_dir)
        (native,) = (root / "hug").glob("_native.*.so")
        binary = root / self.data_dir / "scripts" / "hug"
        platform_tag = checker["macos_platform"]
        return python, abi, platform_tag(platform, native, binary)


commands = {"build_rust": NativeBuild}
if sys.platform == "darwin":
    commands["bdist_wheel"] = MacOSWheel
setup(cmdclass=commands)

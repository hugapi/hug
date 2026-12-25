"""Build an interpreter-independent wheel containing a native editor script."""

import os
import runpy
import sys
from pathlib import Path

from setuptools import setup
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools_rust import build_rust

DESIGNER = Path(__file__).resolve().parent
ROOT = DESIGNER.parent
checker = runpy.run_path(str(ROOT / "tools/check_wheel.py"))


class NativeBuild(build_rust):
    def run_for_extension(self, ext):
        # Apply the same path hygiene for direct and paired wheel builds.
        env = os.environ.copy()
        env.setdefault("CARGO_TARGET_DIR", str(DESIGNER / "target"))
        extra = checker["rust_path_flags"](ROOT, env)
        key = "CARGO_ENCODED_RUSTFLAGS"
        configured = checker["configured_rustflags"](DESIGNER, env)
        os.environ[key] = checker["encoded_rustflags"](env, extra, configured)
        try:
            return super().run_for_extension(ext)
        finally:
            if key in env:
                os.environ[key] = env[key]
            else:
                del os.environ[key]


class NativeWheel(bdist_wheel):
    def get_tag(self):
        # Rust runs in a separate process. The stdlib launcher imports no
        # Python extension. Requires-Python sets the interpreter floor.
        _, _, platform = super().get_tag()
        if sys.platform == "darwin":
            platform = self.macos_tag(platform)
        return "py3", "none", platform

    def macos_tag(self, platform):
        from wheel.macosx_libfile import extract_macosx_min_system_version

        binary = Path(self.bdist_dir) / self.data_dir / "scripts" / "hug-designer"
        # The optional package ships only one native artifact.
        native_tag = checker["macos_platform"]
        platform = native_tag(platform, binary, binary)
        # wheel only scans .so and .dylib files. Read the standalone
        # executable too, especially for arm64 on a universal interpreter.
        minimum = extract_macosx_min_system_version(str(binary))
        if minimum is None:
            raise ValueError("Missing editor deployment target.")
        _, major, minor, arch = platform.split("_", 3)
        version = max((int(major), int(minor)), minimum[:2])
        return f"macosx_{version[0]}_{0 if version[0] > 10 else version[1]}_{arch}"


setup(cmdclass={"build_rust": NativeBuild, "bdist_wheel": NativeWheel})

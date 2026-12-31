"""Build both native files without local source prefixes and check macOS tags."""

import gzip
import json
import os
import runpy
import sys
import tarfile
import tomllib
from pathlib import Path

from setuptools import setup
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools.command.build_py import build_py
from setuptools.command.sdist import sdist
from setuptools_rust import build_rust

ROOT = Path(__file__).resolve().parent
checker = runpy.run_path(str(ROOT / "tools/check_wheel.py"))


class ApplicationSources(build_py):
    """Package the same session bridge for terminals without a graphical client."""

    def run(self):
        super().run()
        target = Path(self.build_lib) / "hug" / "_flutter_sources"
        target.mkdir(parents=True, exist_ok=True)
        for name in (
            "lib/components.dart",
            "lib/controls.dart",
            "lib/appearance.dart",
            "lib/image_proof.dart",
            "lib/record_views.dart",
            "lib/record_clock.dart",
            "lib/browser.dart",
            "lib/pipe.dart",
            "web/index.html",
            "web/launch.js",
        ):
            self.copy_file(str(ROOT / "flutter" / name), str(target / Path(name).name))

    def find_package_modules(self, package, package_dir):
        modules = super().find_package_modules(package, package_dir)
        if package == "hug":
            modules.append(("hug", "_app_session", "flutter/runtime.py"))
        return modules


class SourceArchive(sdist):
    """Pack the setuptools release tree without host account or clock metadata."""

    def make_archive(self, base_name, format, root_dir=None, base_dir=None, **kwargs):
        if format != "gztar" or root_dir is not None or not base_dir:
            return super().make_archive(base_name, format, root_dir, base_dir, **kwargs)

        epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
        if not 0 <= epoch < 2**32:
            raise ValueError("SOURCE_DATE_EPOCH must fit the gzip timestamp.")

        def normalize(member):
            if not (member.isfile() or member.isdir()):
                raise ValueError(f"Unexpected source archive entry: {member.name}")
            member.uid = member.gid = 0
            member.uname = member.gname = ""
            member.mtime = epoch
            member.mode = 0o755 if member.isdir() else 0o644
            return member

        output = Path(f"{base_name}.tar.gz")
        output.parent.mkdir(parents=True, exist_ok=True)
        with (
            output.open("wb") as stream,
            gzip.GzipFile(
                filename="", mode="wb", fileobj=stream, mtime=epoch
            ) as compressed,
            tarfile.open(
                fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT
            ) as archive,
        ):
            archive.add(base_dir, arcname=Path(base_dir).name, filter=normalize)
        return str(output)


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


commands = {
    "build_py": ApplicationSources,
    "build_rust": NativeBuild,
    "sdist": SourceArchive,
}
if sys.platform == "darwin":
    commands["bdist_wheel"] = MacOSWheel
# Generate both aggregate extras from the individual requirements, including
# any version constraints, dependency extras and environment markers.
extras = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["tool"]["hug"][
    "extras"
]
aggregate = list(dict.fromkeys(item for group in extras.values() for item in group))
setup(
    cmdclass=commands,
    extras_require={**extras, "all": aggregate, "everything": aggregate},
)

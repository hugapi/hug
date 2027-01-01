"""HOPE 321 experiment: compare combined and exactly pinned split distributions.

Run from a build environment with pip, build, setuptools, and setuptools-rust.
Each layout starts with an empty Cargo target. Do not use these artifacts for release.
"""

import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import venv
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def stage(work: Path) -> None:
    """Make an isolated source copy without cached build or egg metadata."""
    for name in (
        "Cargo.toml",
        "Cargo.lock",
        "README.md",
        "LICENSE",
        "THIRD_PARTY_NOTICES.txt",
        "setup.cfg",
    ):
        shutil.copy(ROOT / name, work)
    # The CLI embeds the manual at compile time. Stage its Markdown guides
    # and reference modules without copying example databases or build output.
    for pattern in (
        "artwork/hug-3/banner.png",
        "artwork/hug-3/logo.png",
        "artwork/hug-3/icon.png",
        "docs/**/*.md",
        "examples/shipping/file.py",
        "examples/six_interfaces/app.py",
        "examples/express/file.py",
        "examples/timer/timer.py",
    ):
        for source in ROOT.glob(pattern):
            if not source.is_file() or source.is_symlink():
                continue
            destination = work / source.relative_to(ROOT)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(source, destination)
    shutil.copytree(ROOT / "crates", work / "crates")
    shutil.copytree(
        ROOT / "python/_hug_dev",
        work / "python/_hug_dev",
        ignore=shutil.ignore_patterns("*.so", "*.pyd", "__pycache__"),
    )


def build(work: Path, config: str, output: Path) -> None:
    (work / "pyproject.toml").write_text(config, encoding="utf-8")
    env = dict(os.environ, CARGO_TARGET_DIR=str(output.with_suffix(".target")))
    # Experimental layouts omit setup.py. Give both halves the same remaps
    # so compiling the split extension can reuse the CLI's dependencies.
    checker = runpy.run_path(str(ROOT / "tools/check_wheel.py"))
    flags = checker["rust_path_flags"](work.parent, env)
    configured = checker["configured_rustflags"](work, env)
    env["CARGO_ENCODED_RUSTFLAGS"] = checker["encoded_rustflags"](
        env, flags, configured
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "build",
            "--no-isolation",
            "--wheel",
            "--outdir",
            output,
        ],
        cwd=work,
        check=False,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        lines = (result.stdout + result.stderr).splitlines()
        summary = "\n".join(line[:240] for line in lines if "Running `" not in line)
        raise RuntimeError(summary[-2000:])


def shared_text_bytes(paths: list[Path]) -> int | None:
    """Estimate duplicate text from equal-sized, equally named ELF symbols.

    Counts no inlining. Exact instruction identity is not implied.
    """
    if sys.platform != "linux" or shutil.which("nm") is None:
        return None

    def text(path):
        symbols = subprocess.check_output(
            ["nm", "--defined-only", "--print-size", path], text=True
        )
        result = set()
        for line in symbols.splitlines():
            parts = line.split(maxsplit=3)
            if len(parts) == 4 and parts[2] in ("t", "T"):
                result.add((parts[3], int(parts[1], 16)))
        return result

    first, second = map(text, paths)
    if not first or not second:
        return None
    return sum(size for name, size in first & second)


def measure(folder: Path, version: str) -> dict:
    wheels = sorted(folder.glob("*.whl"))
    result = {}
    for path in wheels:
        with ZipFile(path) as wheel:
            result[path.name] = {
                "bytes": path.stat().st_size,
                "unpacked_bytes": sum(i.file_size for i in wheel.infolist()),
                "native_payload": {
                    i.filename: i.file_size
                    for i in wheel.infolist()
                    if ".data/scripts/" in i.filename
                    or i.filename.endswith((".so", ".pyd"))
                },
            }
    with tempfile.TemporaryDirectory(prefix="hug compare ") as tmp:
        venv.EnvBuilder(with_pip=False).create(tmp)
        scripts = Path(tmp) / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        env = dict(os.environ, VIRTUAL_ENV=tmp, PATH=str(scripts))
        start = time.monotonic()
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "pip",
                "--python",
                python,
                "install",
                "-q",
                "--no-cache-dir",
                "--no-index",
                "--only-binary=:all:",
                "--find-links",
                folder,
                f"hug=={version}",
            ],
            check=True,
            cwd=tmp,
            env=env,
        )
        result["offline_install_seconds"] = time.monotonic() - start
        executable = scripts / ("hug.exe" if os.name == "nt" else "hug")
        extension = Path(
            subprocess.check_output(
                [
                    python,
                    "-I",
                    "-c",
                    "from hug import _native; print(_native.__file__)",
                ],
                text=True,
                cwd=tmp,
                env=env,
            ).strip()
        )
        result["estimated_shared_text_bytes"] = shared_text_bytes(
            [executable, extension]
        )
        subprocess.run(
            [python, "-I", ROOT / "tests/test_packaging.py"],
            check=True,
            cwd=tmp,
            env=env,
        )
    return result


def compare(work: Path) -> dict:
    config = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    version = tomllib.loads(config)["project"]["version"]
    binary_table = "[[tool.setuptools-rust.bins]]"
    extension_only, binary = config.split(binary_table)
    # A CLI wheel contains only the executable. The extension distribution
    # owns the package name and resolves the matching native CLI as a dependency.
    cli_only = f'''[build-system]
requires = ["setuptools>=77", "setuptools-rust>=1.12"]
build-backend = "setuptools.build_meta"

[project]
name = "hug-native-cli"
version = "{version}"

[tool.setuptools]
packages = []

{binary_table}{binary}
'''
    extension_only = extension_only.replace(
        "[project]", f'[project]\ndependencies = ["hug-native-cli=={version}"]'
    )
    snapshot = work / "source"
    snapshot.mkdir()
    stage(snapshot)
    result = {}
    for name, configs in [
        ("combined", [config]),
        ("split", [cli_only, extension_only]),
    ]:
        output = work / name
        start = time.monotonic()
        for index, cfg in enumerate(configs):
            source = work / f"{name}-{index}"
            shutil.copytree(snapshot, source)
            if cfg == cli_only:
                (source / "setup.cfg").unlink()  # No extension or abi3 tag.
            build(source, cfg, output)
        elapsed = time.monotonic() - start
        result[name] = measure(output, version)
        result[name]["staging_and_build_seconds"] = elapsed
    return result


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="hug-wheel-experiment-") as temp:
        print(json.dumps(compare(Path(temp)), indent=2))

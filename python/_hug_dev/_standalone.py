"""An offline wheel set beside an ordinary source document in a stored ZIP."""

import hashlib
import io
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

_MAX = 128 * 1024 * 1024
_SOURCE = "hug-source-1.json"
_WHEEL = re.compile(
    r"([A-Za-z0-9_][A-Za-z0-9_.]*)-[A-Za-z0-9_.+!]+(?:-[0-9][A-Za-z0-9_]*)?(?:-[A-Za-z0-9_.]+){3}\.whl"
)


# hug-dev and what it needs to run.
_HUG = {"hug", "hug-cli", "hug-storage", "hug-tui", "hug-dev"}


def _check(names):
    projects = set()
    for name in names:
        match = _WHEEL.fullmatch(name)
        if not match:
            raise ValueError(f"Expected a wheel filename, got {name!a}")
        project = re.sub(r"[_.]+", "-", match[1].lower())
        if project in projects:
            raise ValueError(f"Choose only one wheel for {project}")
        projects.add(project)
    if missing := sorted(_HUG - projects):
        raise ValueError(
            "Supply --wheel PATH to the trusted wheels of Hug. Missing "
            + ", ".join(missing)
        )
    if len(projects) > 64:
        raise ValueError("Include at most 64 wheels")


def _helper(path):
    # A separate trusted zipapp. Never run an importer out of the app archive.
    files = {
        "__main__.py": b"from hug._bundle import main\nmain(installer=True)\n",
        "hug/__init__.py": b"",
    }
    for module in ("_bundle.py", "_standalone.py"):
        files["hug/" + module] = Path(__file__).with_name(module).read_bytes()
    with path.open("xb") as stream:
        try:
            stream.write(b"#!/usr/bin/env -S python3 -ISB\n")
            with zipfile.ZipFile(stream, "w") as helper:
                for name, contents in files.items():
                    # Stable timestamps let recipients compare a trusted helper hash.
                    helper.writestr(zipfile.ZipInfo(name), contents)
            os.fchmod(stream.fileno(), 0o700)
        except Exception:
            path.unlink()
            raise


def build(output, data, wheels):
    _check(path.name for path in wheels)
    helper = output.with_name(output.name + "-installer")
    with output.open("xb") as stream:
        try:
            os.fchmod(stream.fileno(), 0o600)
            with zipfile.ZipFile(stream, "w") as archive:
                archive.writestr(_SOURCE, data)
                for path in wheels:
                    if (
                        path.is_symlink()
                        or not path.is_file()
                        or not zipfile.is_zipfile(path)
                    ):
                        raise ValueError(f"Expected a regular wheel at {path}")
                    if stream.tell() + path.stat().st_size > _MAX:
                        raise ValueError("Keep standalone archives within 128 MiB")
                    archive.write(path, path.name)
            if stream.tell() > _MAX:
                raise ValueError("Keep standalone archives within 128 MiB")
            _helper(helper)
        except Exception:
            output.unlink()
            raise
    print(
        f"Built separate Linux installer {helper}. Verify it independently before use."
    )


def unpack(data, source_limit):
    """Read bounded data only. Never extract paths or open wheels during inspection."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        if _SOURCE not in names or len(names) != len(set(names)):
            raise ValueError("Expected one source document and unique wheels")
        names.remove(_SOURCE)
        _check(names)
        if archive.getinfo(_SOURCE).file_size > source_limit:
            raise ValueError("Keep source within 2 MiB")
        for entry in archive.infolist():
            if (
                entry.orig_filename != entry.filename
                or entry.compress_type != zipfile.ZIP_STORED
                or entry.file_size != entry.compress_size
                or entry.flag_bits & 1
            ):
                raise ValueError("Expected plain stored files in standalone archive")
        return archive.read(_SOURCE), {name: archive.read(name) for name in names}


def inventory(wheels):
    return {name: hashlib.sha256(data).hexdigest() for name, data in wheels.items()}


def install(destination, wheels):
    runtime = destination.absolute() / ".runtime"
    python = runtime / "bin/python"
    # Keep pip away from user settings, requirements directives and dependency URLs.
    env = {"PATH": os.defpath, "PIP_CONFIG_FILE": os.devnull}
    with tempfile.TemporaryDirectory(dir=destination.absolute()) as staging:
        paths = []
        for name, data in wheels.items():
            path = Path(staging) / name
            path.write_bytes(data)
            paths.append(path)
        try:
            subprocess.run(
                [sys.executable, "-I", "-m", "venv", runtime],
                cwd=staging,
                env=env,
                check=True,
            )
            subprocess.run(
                [
                    python,
                    "-I",
                    "-m",
                    "pip",
                    "--isolated",
                    "--disable-pip-version-check",
                    "--no-cache-dir",
                    "install",
                    "--no-index",
                    "--no-deps",
                    "--no-compile",
                    "--only-binary=:all:",
                    *paths,
                ],
                cwd=staging,
                env=env,
                check=True,
            )
        except subprocess.CalledProcessError as exc:
            raise ValueError(
                "Offline install failed. Check venv, ensurepip and wheel compatibility"
            ) from exc
    if not python.with_name("hug").is_file():
        raise ValueError("Hug wheel did not provide a launcher")
    return python

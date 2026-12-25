"""Exercise an offline upgrade between two trusted local Hug wheel releases."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import venv
import zipfile
from email.parser import BytesHeaderParser
from pathlib import Path

from packaging.utils import parse_wheel_filename
from packaging.version import Version

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_wheel import clean_environment, verify_record

APP = """import sqlite3
from pathlib import Path

Path("imported").touch()


def save_rate():
    with sqlite3.connect("rates.db") as db:
        db.execute("CREATE TABLE shipping (rate REAL)")
        db.execute("INSERT INTO shipping VALUES (4.50)")
    return 1


def calculate_shipping(weight: float):
    with sqlite3.connect("rates.db") as db:
        rate, = db.execute("SELECT rate FROM shipping").fetchone()
    return weight * rate
"""

IDENTITY = """
import importlib.metadata
import json
from hug import _native, _worker

print(json.dumps([
    importlib.metadata.version("hug"),
    _worker._VERSION, _native.version(), _worker._PROTOCOL, _native.PROTOCOL,
]))
"""


def release(wheel):
    name, version, _, _ = parse_wheel_filename(wheel.name)
    if name != "hug" or version.major != 3:
        raise ValueError("Expected a Hug 3 wheel.")
    with zipfile.ZipFile(wheel) as archive:
        info = f"hug-{version}.dist-info"
        metadata = BytesHeaderParser().parsebytes(archive.read(f"{info}/METADATA"))
        if metadata["Name"] != "hug" or metadata["Version"] != str(version):
            raise ValueError("Wheel metadata and filename disagree.")
        verify_record(archive, f"{info}/RECORD", {})
    return version


def inventory(directory):
    return {
        path.relative_to(directory)
        for path in directory.rglob("*")
        if path.is_file() or path.is_symlink()
    }


def check(previous, following):
    old, new = release(previous), release(following)
    if new <= old:
        raise ValueError("The second wheel must be a newer release.")
    with tempfile.TemporaryDirectory(prefix="hug upgrade ") as work:
        directory = Path(work) / "isolated environment"
        venv.EnvBuilder(with_pip=False).create(directory)
        scripts = directory / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        hug = scripts / ("hug.exe" if os.name == "nt" else "hug")
        saved = Path(work) / ("old-" + hug.name)
        project = Path(work) / "shipping project"
        project.mkdir()
        (project / "app.py").write_text(APP, encoding="utf-8")
        marker = project / "imported"
        env = clean_environment(directory, scripts)
        env["HUG_PYTHON"] = str(python)
        initial = inventory(directory)

        def run(*args, code=0):
            result = subprocess.run(
                args,
                cwd=project,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            if result.returncode != code:
                raise RuntimeError(
                    f"{args} returned {result.returncode}: {result.stdout} {result.stderr}"
                )
            return result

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

        def install(wheel, expected, *options):
            run(
                *pip,
                "install",
                "--no-index",
                "--no-deps",
                "--only-binary=:all:",
                *options,
                wheel,
            )
            run(*pip, "check")
            metadata, adapter, native, protocol, extension_protocol = json.loads(
                run(python, "-I", "-c", IDENTITY).stdout
            )
            if (
                metadata != str(expected)
                or adapter != native
                or Version(native) != expected
                or protocol != extension_protocol
                or run(hug, "--version").stdout.strip() != f"hug {native}"
            ):
                raise RuntimeError(
                    "Installed package, adapter, extension and CLI disagree."
                )
            print(
                f"{wheel.name} sha256={hashlib.sha256(wheel.read_bytes()).hexdigest()} protocol={protocol}"
            )
            return native

        former = install(previous, old)
        shutil.copy2(hug, saved)
        if run(saved, "run", "app.py:save_rate").stdout.strip() != "1":
            raise RuntimeError("Former CLI could not initialize the SQLite project.")
        marker.rename(project / "first-import")
        current = install(following, new, "--upgrade")
        target = "app.py:calculate_shipping"
        stale = run(saved, "run", target, "10", code=1)
        if (
            marker.exists()
            or stale.stdout
            or not all(
                phrase in stale.stderr
                for phrase in (
                    f"Expected Hug {former}",
                    f"adapter {current}",
                    f"extension {current}",
                    "HUG_PYTHON",
                )
            )
        ):
            raise RuntimeError(f"Expected a pre-import version refusal: {stale.stderr}")

        plan = json.loads(run(hug, "inspect", target, "--json").stdout)
        if (
            marker.exists()
            or plan["name"] != "calculate_shipping"
            or plan["evidence"] != "source"
            or [field["name"] for field in plan["fields"]] != ["weight"]
        ):
            raise RuntimeError(
                "Expected source-only inspection without project import."
            )
        if (
            run(hug, "run", target, "10").stdout.strip() != "45.0"
            or not marker.exists()
        ):
            raise RuntimeError("Upgraded CLI failed to read the original rate.")
        run(*pip, "uninstall", "-y", "hug")
        final = inventory(directory)
        if final != initial:
            raise RuntimeError(
                f"Unexpected files after removal: {sorted(final ^ initial)}"
            )
        run(
            python,
            "-I",
            "-c",
            "import importlib.util; raise SystemExit(importlib.util.find_spec('hug') is not None)",
        )
        print(
            "Verified stale CLI refusal, inspection, SQLite quote 45.0 and clean removal."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("following", type=Path)
    args = parser.parse_args()
    try:
        check(args.previous.resolve(strict=True), args.following.resolve(strict=True))
    except (ValueError, FileNotFoundError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))

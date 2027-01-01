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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_wheel import clean_environment, companions, verify_record

APP = """import sqlite3
from pathlib import Path

Path("imported").touch()


def save_rate():
    with sqlite3.connect("rates.db") as db:
        db.execute("CREATE TABLE shipping (rate REAL)")
        db.execute("INSERT INTO shipping VALUES (4.50)")
    return 1


def change_rate(rate: float):
    with sqlite3.connect("rates.db") as db:
        db.execute("UPDATE shipping SET rate = ?", (rate,))
    return rate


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
    from packaging.utils import parse_wheel_filename

    name, version, _, _ = parse_wheel_filename(wheel.name)
    if name not in ("hug", "hug-dev") or version.major != 3:
        raise ValueError("Expected a Hug 3 wheel.")
    with zipfile.ZipFile(wheel) as archive:
        info = f"{wheel.name.split('-')[0]}-{version}.dist-info"
        metadata = BytesHeaderParser().parsebytes(archive.read(f"{info}/METADATA"))
        if metadata["Name"] != name or metadata["Version"] != str(version):
            raise ValueError("Wheel metadata and filename disagree.")
        verify_record(archive, f"{info}/RECORD", {})
    return version


def inventory(directory):
    return {
        path.relative_to(directory)
        for path in directory.rglob("*")
        if path.is_file() or path.is_symlink()
    }


def verify_refusal(result, marker, expected, actual):
    if (
        marker.exists()
        or result.returncode != 1
        or result.stdout
        or not all(
            phrase in result.stderr
            for phrase in (
                f"Expected Hug {expected} ",
                f"adapter {actual},",
                f"extension {actual} ",
                "HUG_PYTHON",
            )
        )
    ):
        raise RuntimeError(f"Expected a pre-import version refusal: {result.stderr}")


def check(previous, following, *, protocol_upgrade=False, release_rollback=False):
    from packaging.version import Version

    rollback = protocol_upgrade or release_rollback
    old, new = release(previous), release(following)
    if protocol_upgrade and new != old:
        raise ValueError("A protocol-only upgrade requires the same release version.")
    if not protocol_upgrade and new <= old:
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
        # A retained CLI has no adjacent interpreter. Do not let activation
        # mask a failure to respect the explicit cross-version selection.
        if rollback:
            env.pop("VIRTUAL_ENV")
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
            if bool(companions(previous)) != bool(companions(following)):
                # One wheel had everything. Without dependencies pip can remove
                # it after the others came, and the hug command with it.
                run(
                    *pip,
                    "uninstall",
                    "--yes",
                    "hug",
                    "hug-cli",
                    "hug-storage",
                    "hug-tui",
                    "hug-dev",
                )
            run(
                *pip,
                "install",
                "--no-index",
                "--no-deps",
                "--only-binary=:all:",
                *options,
                *companions(wheel),
                wheel,
            )
            run(*pip, "check")
            run(
                python,
                "-IB",
                Path(__file__).with_name("check_wheel.py").resolve(),
                "--installed",
                wheel,
            )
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
            # The historical release baseline predates the CLI flag.
            if rollback and (
                not protocol.isascii()
                or not protocol.isdecimal()
                or run(hug, "--protocol").stdout.strip()
                != f"{native}+protocol.{protocol}"
            ):
                raise RuntimeError("Installed CLI and worker protocol disagree.")
            return f"{native} protocol {protocol}", int(protocol)

        former, prior_protocol = install(previous, old)
        shutil.copy2(hug, saved)
        if run(saved, "run", "app.py:save_rate").stdout.strip() != "1":
            raise RuntimeError("Former CLI could not initialize the SQLite project.")
        marker.unlink()
        target = "app.py:calculate_shipping"

        def quote(expected="45.0"):
            if (
                run(hug, "run", target, "10").stdout.strip() != expected
                or not marker.exists()
            ):
                raise RuntimeError("Installed CLI failed to read the original rate.")
            marker.unlink()

        if rollback:
            quote()
            current, protocol = install(following, new, "--force-reinstall")
            if protocol_upgrade and protocol <= prior_protocol:
                raise ValueError("The second wheel must have a newer protocol.")
        else:
            current, _ = install(following, new, "--upgrade")
        verify_refusal(run(saved, "run", target, "10", code=1), marker, former, current)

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
        quote()
        if rollback:
            database = project / "rates.db"
            backup = database.read_bytes()
            if run(hug, "run", "app.py:change_rate", "1.25").stdout.strip() != "1.25":
                raise RuntimeError("Candidate did not write the disposable rate.")
            marker.unlink()
            quote("12.5")
            retained = Path(work) / ("new-" + hug.name)
            shutil.copy2(hug, retained)
            restored, _ = install(previous, old, "--force-reinstall")
            if restored != former:
                raise RuntimeError("Rollback did not restore the former protocol.")
            verify_refusal(
                run(retained, "run", target, "10", code=1), marker, current, former
            )
            quote("12.5")
            database.write_bytes(backup)
            quote()
            if install(following, new, "--force-reinstall")[0] != current:
                raise RuntimeError("Reactivation did not restore the candidate.")
            quote()
            print(
                "Candidate write, older reader, database restore and reactivation passed."
            )
            print("Verified rollback and pre-import refusal in both directions.")
        run(
            *pip,
            "uninstall",
            "-y",
            "hug",
            "hug-cli",
            "hug-storage",
            "hug-tui",
            "hug-dev",
        )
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
    parser.add_argument(
        "following", type=Path, help="Its pure wheels must be in the same folder"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--release-rollback",
        action="store_true",
        help="Require a newer release, then restore the earlier wheel and check its data.",
    )
    mode.add_argument(
        "--protocol-upgrade",
        action="store_true",
        help="Exercise a newer worker protocol at the same package version, then roll back.",
    )
    args = parser.parse_args()
    try:
        check(
            args.previous.resolve(strict=True),
            args.following.resolve(strict=True),
            protocol_upgrade=args.protocol_upgrade,
            release_rollback=args.release_rollback,
        )
    except (ValueError, FileNotFoundError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))

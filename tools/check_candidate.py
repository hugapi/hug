"""Verify one local Hug distribution through upgrade, rollback and Studio previews."""

import argparse
import json
import os
import platform
import re
import runpy
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path
from zipfile import BadZipFile, ZipFile

TOOLS = Path(__file__).resolve().parent
wheel = runpy.run_path(str(TOOLS / "check_wheel.py"))
verify_pair = runpy.run_path(str(TOOLS / "verify_pair.py"))["verify"]


def commit(value):
    if not re.fullmatch(r"[0-9a-f]{40}", value):
        raise argparse.ArgumentTypeError(
            "Supply the full lowercase Git commit ID or omit it."
        )
    return value


def verify_manual(core, expected):
    """Re-export the embedded manual without comparing an older build to HEAD."""
    with tempfile.TemporaryDirectory(prefix="candidate manual ") as work:
        root = Path(work)
        cli = root / ("hug.exe" if os.name == "nt" else "hug")
        with ZipFile(core) as archive:
            (script,) = [
                p for p in archive.namelist() if p.endswith(f".data/scripts/{cli.name}")
            ]
            cli.write_bytes(archive.read(script))
        cli.chmod(0o700)
        manual = root / "manual"
        subprocess.run(
            [cli, "docs", "--manual", "--build", manual],
            cwd=root,
            env=wheel["clean_environment"](root, root),
            check=True,
            timeout=60,
        )
        if wheel["manual_identity"](manual) != expected:
            raise ValueError("The exported manual differs from the wheel receipt.")


def read_receipt(path):
    receipt = json.loads(path.read_bytes())
    # Releases since the shared core pin pure wheels beside the toolkit.
    pure = {"hug", "hug_cli", "hug_storage", "hug_tui"}
    if not isinstance(receipt, dict) or receipt.keys() - pure != {
        "wheel",
        "sdist",
        "manual",
        "protocol",
    }:
        raise ValueError("Expected the original wheel receipt.")
    for kind in ("wheel", "sdist", *sorted(pure & receipt.keys())):
        record = receipt[kind]
        if (
            not isinstance(record, dict)
            or record.keys() != {"name", "sha256"}
            or not isinstance(record["name"], str)
            or not isinstance(record["sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"])
        ):
            raise ValueError(f"Expected a {kind} name and SHA-256 in the receipt.")
    manual = receipt["manual"]
    if (
        not isinstance(manual, dict)
        or manual.keys() != {"files", "sha256"}
        or type(manual["files"]) is not int
        or manual["files"] < 1
        or not isinstance(manual["sha256"], str)
        or not re.fullmatch("[a-f0-9]{64}", manual["sha256"])
    ):
        raise ValueError("Expected a nonempty manual and a SHA-256 digest.")
    return receipt


def platform_wheel(path, candidate):
    """Compare portable claims without executing or endorsing another binary."""
    other = read_receipt(path)
    source = candidate["sdist"]["name"]
    artifact = other["wheel"]
    if other["sdist"]["name"] != source or not re.fullmatch(
        re.escape(source.removesuffix(".tar.gz")) + r"-cp311-abi3-[\w.]+\.whl",
        artifact["name"],
        re.ASCII,
    ):
        raise ValueError("Expected a platform wheel receipt for the same release.")
    if other["protocol"] != candidate["protocol"]:
        raise ValueError("Platform protocol differs from the candidate.")
    if other["manual"] != candidate["manual"]:
        raise ValueError("Platform manual differs from the candidate.")
    return artifact


def check(options):
    if options.output.exists():
        raise FileExistsError("Choose a new result file.")
    dist = options.dist.resolve()
    if not dist.is_dir():
        raise ValueError("Use the directory with the checked wheel and source archive.")
    receipt = read_receipt(options.receipt)
    wheel["verify_unchanged"](dist, receipt)
    compared = [platform_wheel(path, receipt) for path in options.platform_receipt]
    core = dist / receipt["wheel"]["name"]
    previous = options.previous.resolve()
    baseline = wheel["artifact"](previous)
    extras = [options.studio, options.flutter]
    paths = [core, *wheel["companions"](core), *extras]
    hashes = {path.name: wheel["artifact"](path)["sha256"] for path in paths}

    subprocess.run(
        [
            sys.executable,
            "-IB",
            TOOLS / "check_upgrade.py",
            "--release-rollback" if options.release_upgrade else "--protocol-upgrade",
            previous,
            core,
        ],
        check=True,
    )
    verify_manual(core, receipt["manual"])
    pair = verify_pair(core, options.studio, flutter=options.flutter)
    if (
        pair["protocol"] != receipt["protocol"]
        or pair["wheels"] != hashes
        or pair["native"] != "ready"
        or pair["web"] != "ready"
    ):
        raise ValueError(
            "Expected previews from the same verified candidate and editor wheels."
        )
    wheel["verify_unchanged"](dist, receipt)
    if wheel["artifact"](previous) != baseline or any(
        wheel["artifact"](path)["sha256"] != hashes[path.name] for path in extras
    ):
        raise ValueError("A companion wheel changed during verification.")

    report = {
        "platform": sysconfig.get_platform(),
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "declared_commits": {
            key: value
            for key in ("core", "previous", "studio")
            if (value := getattr(options, f"{key}_commit"))
        },
        "candidate": receipt,
        "previous": baseline,
        # Keep the legacy launcher field for existing beta homes.
        "protocol_upgrade_and_rollback": "passed",
        "upgrade_mode": "release" if options.release_upgrade else "protocol",
        "previews": pair,
    }
    if compared:
        report["compared_platform_wheels"] = compared
    # Native process cleanup may write unrelated text to stdout on Windows.
    with options.output.open("x", encoding="utf-8", newline="\n") as output:
        print(json.dumps(report, sort_keys=True), file=output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "dist", type=Path, help="Directory checked with check_wheel.py --receipt"
    )
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument(
        "--platform-receipt",
        type=Path,
        action="append",
        default=[],
        help="Compare another platform's release, protocol and manual. Repeat per wheel.",
    )
    parser.add_argument(
        "--previous",
        type=Path,
        required=True,
        help="Previous wheel of this release or an older release with --release-upgrade",
    )
    parser.add_argument(
        "--release-upgrade",
        action="store_true",
        help="Verify an earlier release and rollback instead of a protocol-only change.",
    )
    parser.add_argument("--studio", type=Path, required=True)
    parser.add_argument(
        "--flutter", type=Path, required=True, help="Prebuilt Linux application wheel"
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="New candidate report JSON"
    )
    for name in ("core", "previous", "studio"):
        parser.add_argument(f"--{name}-commit", type=commit)
    options = parser.parse_args(argv)
    try:
        check(options)
    except (
        OSError,
        ValueError,
        BadZipFile,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(1, f"Candidate verification failed: {exc}\n")


if __name__ == "__main__":
    main()

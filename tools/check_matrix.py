"""Compare the six installed wheel receipts without executing downloaded code."""

import os
import re
import runpy
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
candidate = runpy.run_path(str(ROOT / "tools/check_candidate.py"))
PLATFORMS = {
    "ubuntu-24.04-3.12": "linux_x86_64",
    "ubuntu-latest-3.11": "linux_x86_64",
    "ubuntu-latest-3.14": "linux_x86_64",
    "windows-latest-3.12": "win_amd64",
    "macos-latest-3.12": r"macosx_\d+_\d+_arm64",
    "macos-15-intel-3.12": r"macosx_\d+_\d+_x86_64",
}


def compare(folder: Path, commit: str):
    """Return plain receipt paths for a single CI revision in matrix order."""
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Expected one full revision.")
    files = {
        job: folder / f"receipt-{commit}-{job}" / "receipt.json" for job in PLATFORMS
    }
    if set(folder.iterdir()) != {path.parent for path in files.values()}:
        raise ValueError("Expected every platform receipt for the same revision.")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    release = "hug_dev-" + project["project"]["version"]
    baseline = candidate["read_receipt"](next(iter(files.values())))
    if baseline["sdist"]["name"] != release + ".tar.gz":
        raise ValueError("Expected the source archive for this release.")
    if not isinstance(baseline["protocol"], str) or not re.fullmatch(
        r"[0-9A-Za-z.-]+\+protocol\.\d+", baseline["protocol"]
    ):
        raise ValueError("Expected a protocol and an exported manual.")
    for job, path in files.items():
        try:
            artifact = candidate["platform_wheel"](path, baseline)
        except (OSError, ValueError) as error:
            raise ValueError(f"{job}: {error}") from error
        expected = re.escape(release) + "-cp311-abi3-" + PLATFORMS[job] + r"\.whl"
        if not re.fullmatch(expected, artifact["name"], re.ASCII):
            raise ValueError(f"Unexpected wheel platform for {job}.")
    return files


if __name__ == "__main__":
    paths = compare(Path(sys.argv[1]), os.environ["GITHUB_SHA"])
    print("All installed wheels agree on release, protocol and manual.")
    for job, path in paths.items():
        print(job, candidate["read_receipt"](path)["wheel"]["sha256"])

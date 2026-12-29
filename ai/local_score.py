"""Evaluate local completions in disposable Linux namespaces. No network or host writes."""

import argparse
import hashlib
import json
import runpy
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRIALS = runpy.run_path(str(HERE / "trials.py"))
DRIVER = runpy.run_path(str(HERE / "local_trial.py"))

PROBE = """
import runpy, subprocess, sys
from pathlib import Path

verify = runpy.run_path("/trials.py")["verify"]
app, arm, phase = sys.argv[1:]
try:
    passed = verify(Path("/work"), app, arm, int(phase))
except subprocess.TimeoutExpired:
    sys.exit(72)
except (UnicodeError, IsADirectoryError):
    sys.exit(71)
sys.exit(0 if passed else 71)
"""


def isolated(source, app, arm, phase):
    """Mount only the system runtime, clean venv, oracle and one UTF-8 file."""
    if sys.prefix == sys.base_prefix:
        raise RuntimeError("Use a disposable venv with the installed Hug wheel")
    if not source.is_file() or source.is_symlink() or source.stat().st_size > 6000:
        raise ValueError("Expected a single small submission")
    command = [
        "bwrap",
        "--die-with-parent",
        "--unshare-all",
        "--new-session",
        "--clearenv",
        "--setenv",
        "PATH",
        "/venv/bin:/usr/bin",
        "--setenv",
        "HOME",
        "/work",
        "--setenv",
        "TMPDIR",
        "/work",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--ro-bind",
        sys.prefix,
        "/venv",
        "--ro-bind",
        HERE / "trials.py",
        "/trials.py",
        "--size",
        str(8 * 1024**2),
        "--tmpfs",
        "/work",
        "--chdir",
        "/work",
        "--ro-bind",
        source.resolve(),
        "/work/file.py",
        "/usr/bin/prlimit",
        "--cpu=15",
        "--as=2147483648",
        "--fsize=1048576",
        "--nofile=128",
        "--",
        "/venv/bin/python",
        "-I",
        "-B",
        "-c",
        PROBE,
        app,
        arm,
        str(phase),
    ]
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "timeout"
    if result.returncode == 72:
        return "timeout"
    if result.returncode not in (0, 71):
        raise RuntimeError(
            f"Isolated test process failed ({result.returncode}). Check bwrap, prlimit and the clean venv."
        )
    return "pass" if result.returncode == 0 else "behavior"


def validate(root):
    plan = json.loads((root / "plan.json").read_text("utf8"))
    inputs = {
        "guide": DRIVER["GUIDE"].encode(),
        "driver": (HERE / "local_trial.py").read_bytes(),
        "tasks": (HERE / "trials.py").read_bytes(),
    }
    if any(
        hashlib.sha256(data).hexdigest() != plan[name] for name, data in inputs.items()
    ):
        raise ValueError("Trial inputs changed")
    first = plan["runs"][0]
    models = [first["model"], first["handoff"]]
    if not any(
        plan["runs"] == TRIALS["schedule"](order, 301)
        for order in (models, models[::-1])
    ):
        raise ValueError("Unexpected trial schedule")
    return plan["runs"]


def evaluate(root, edit=None):
    for index, run in enumerate(validate(root)):
        folder = root / f"{index:02}"
        for phase in TRIALS["PHASES"]:
            if edit is not None and phase != edit:
                continue
            path = folder / f"{phase}.txt"
            row = json.loads((folder / f"{phase}.json").read_text("utf8"))
            if (
                row["edit"] != phase
                or hashlib.sha256(path.read_bytes()).hexdigest() != row["source_sha256"]
            ):
                raise ValueError("Submission changed")
            status = (
                isolated(path, run["task"], run["arm"], phase)
                if row["valid"]
                else "format"
            )
            yield {
                **{k: run[k] for k in ("model", "handoff", "trial", "task", "arm")},
                **{
                    k: row[k]
                    for k in (
                        "edit",
                        "seconds",
                        "files_touched",
                        "confidence",
                        "uncached_input",
                        "cached_input",
                        "output",
                        "microdollars",
                        "source_sha256",
                    )
                },
                "evidence": "completion",
                "passed": status == "pass",
                "outcome": status,
            }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--execute-isolated", action="store_true", required=True)
    parser.add_argument("--edit", type=int, choices=TRIALS["PHASES"])
    args = parser.parse_args()
    for record in evaluate(args.root, args.edit):
        print(json.dumps(record), flush=True)

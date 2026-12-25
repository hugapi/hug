"""Compare fresh Hug, Typer and plain Python shipping commands (HOPE 315)."""

import argparse
import hashlib
import json
import math
import os
import platform
import runpy
import subprocess
import sys
import sysconfig
import tempfile
from importlib import metadata
from pathlib import Path
from time import perf_counter_ns

if os.name == "posix":
    import resource

FIXTURE = Path(__file__).resolve().parents[1] / "examples/shipping/file.py"
HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
PYTHON = sys.executable
TYPER = """from functools import wraps
import typer
from file import calculate_shipping

@wraps(calculate_shipping)
def quote(*args, **kwargs):
    print(calculate_shipping(*args, **kwargs))

typer.run(quote)
"""
SCRIPT = """import sys
from file import calculate_shipping
print(calculate_shipping(float(sys.argv[1]), sys.argv[2:] == ["--international"]))
"""
COMMANDS = {
    "hug": [str(HUG), "run", "calculate_shipping"],
    "typer": [PYTHON, "cli.py"],
    "script": [PYTHON, "cli.py"],
}
INPUTS = ["10", "--international"]


def cpu_ns():
    if os.name == "posix":
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        return round((usage.ru_utime + usage.ru_stime) * 1e9)


def launch(root, name, args, expected):
    command = COMMANDS[name] + args
    cwd = root / name
    cpu = cpu_ns()
    start = perf_counter_ns()
    proc = subprocess.run(
        command,
        check=False,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=15,
    )
    elapsed = perf_counter_ns() - start
    used = cpu_ns() - cpu if cpu is not None else None
    if expected is None:
        valid = (
            proc.returncode == 2
            and not proc.stdout
            and "weight" in proc.stderr.lower()
            and not (cwd / "called").exists()
        )
    else:
        valid = proc.returncode == 0 and proc.stdout == expected and not proc.stderr
    if not valid:
        raise RuntimeError(f"{name} failed its output check: {proc!r}")
    return {"wall_ns": elapsed, "cpu_ns": used}


def prepare(root):
    source = FIXTURE.read_text(encoding="utf-8")
    for name in COMMANDS:
        folder = root / name
        folder.mkdir()
        if name != "hug":
            (folder / "cli.py").write_text(TYPER if name == "typer" else SCRIPT)
        target = folder / "file.py"
        if name != "script":
            # Only the rejection check gets a side effect. Timings use the original.
            marked = source.replace(
                "    return weight",
                '    open("called", "w").close()\n    return weight',
            )
            if marked == source:
                raise ValueError(
                    "Shipping fixture changed. Update the rejection probe."
                )
            target.write_text(marked)
            launch(root, name, ["invalid"], None)
        target.write_text(source)
        launch(root, name, ["10"], "12.5\n")
        launch(root, name, INPUTS, "45.0\n")


def measure(root, repeat, samples):
    names = list(COMMANDS)
    rows = []
    for i in range(samples):
        offset = (i + repeat) % len(names)
        order = names[offset:] + names[:offset]
        if repeat % 2:
            order.reverse()
        rows.append({name: launch(root, name, INPUTS, "45.0\n") for name in order})
    summaries = {}
    for name in names:
        times = sorted(row[name]["wall_ns"] for row in rows)
        summaries[name] = {
            f"p{p}_ms": times[math.ceil(samples * p / 100) - 1] / 1e6
            for p in (50, 95, 99)
            if samples >= 100 / (100 - p)
        }
    function = runpy.run_path(str(FIXTURE))["calculate_shipping"]
    start = perf_counter_ns()
    for _ in range(10000):
        result = function(10.0, True)
    direct = (perf_counter_ns() - start) / 10000
    if result != 45.0:
        raise ValueError("Wrong direct Python result")
    return {"summary": summaries, "direct_mean_ns": direct, "launches": rows}


def environment():
    def read(path):
        try:
            return Path(path).read_text().strip()
        except OSError:
            return None

    cgroup = (read("/proc/self/cgroup") or "").removeprefix("0::/")
    limits = Path("/sys/fs/cgroup") / cgroup
    model = next(
        (
            line.partition(":")[2].strip()
            for line in (read("/proc/cpuinfo") or "").splitlines()
            if line.startswith("model name")
        ),
        None,
    )
    return {
        "system": platform.platform(),
        "python": sys.version,
        "cpu": model or platform.processor(),
        "logical_cpus": os.cpu_count(),
        "affinity": sorted(os.sched_getaffinity(0))
        if hasattr(os, "sched_getaffinity")
        else None,
        "cpu_max": read(limits / "cpu.max"),
        "memory_max": read(limits / "memory.max"),
        "packages": {d.name: d.version for d in metadata.distributions()},
        "hug_sha256": hashlib.sha256(HUG.read_bytes()).hexdigest(),
        "wheel_sha256": json.loads(
            metadata.distribution("hug").read_text("direct_url.json") or "{}"
        )
        .get("archive_info", {})
        .get("hashes", {})
        .get("sha256"),
        "fixture_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        "commands": {name: cmd + INPUTS for name, cmd in COMMANDS.items()},
        "expected_stdout": "45.0\n",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()
    if min(args.samples, args.repeat) < 1:
        parser.error("Expected positive samples and repeat")
    os.environ["HUG_PYTHON"] = PYTHON
    os.environ.pop("PYTHONPATH", None)
    os.environ.pop("PYTHONHOME", None)
    env = environment()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        prepare(root)
        runs = [measure(root, i, args.samples) for i in range(args.repeat)]
    print(json.dumps({"environment": env, "runs": runs}, indent=2))


if __name__ == "__main__":
    main()

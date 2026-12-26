"""Linux resource diagnostics across irregular development saves and no-edit controls."""

import argparse
import gzip
import hashlib
import json
import os
import random
import runpy
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

HERE = Path(__file__).resolve().parent
EDITS = runpy.run_path(str(HERE / "reload_edits.py"))
RELOAD = EDITS["RELOAD"]
COMMON = RELOAD["COMMON"]


def stat(pid):
    # The parenthesized comm may itself contain spaces or closing parentheses.
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return {
        "pid": pid,
        "start_ticks": int(fields[19]),
        "cpu_ticks": int(fields[11]) + int(fields[12]),
        "reaped_ticks": int(fields[13]) + int(fields[14]),
        "threads": int(fields[17]),
    }


def children(pid):
    return [
        int(child)
        for task in Path(f"/proc/{pid}/task").iterdir()
        for child in (task / "children").read_text().split()
    ]


def process(pid):
    path = Path(f"/proc/{pid}")
    mem = {}
    for line in (path / "smaps_rollup").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in ("Rss", "Pss", "Private_Clean", "Private_Dirty"):
            mem[key] = int(value.split()[0])
    return stat(pid) | {
        "fds": len(list((path / "fd").iterdir())),
        "rss_kib": mem["Rss"],
        "pss_kib": mem["Pss"],
        "private_kib": mem["Private_Clean"] + mem["Private_Dirty"],
    }


def identity(row):
    return row["pid"], row["start_ticks"]


def gone(worker):
    try:
        return identity(stat(worker["pid"])) != identity(worker)
    except FileNotFoundError:
        return True


def checkpoint(pid, start):
    workers = children(pid)
    if len(workers) != 1 or children(workers[0]):
        raise RuntimeError("Expected one development worker and no grandchildren")
    return {
        "ns": time.perf_counter_ns() - start,
        "supervisor": process(pid),
        "worker": process(workers[0]),
    }


def trial(root, board, pauses, schedule=None):
    if board:
        source = EDITS["BOARD"].read_text()
        sources = [
            source.replace(EDITS["TITLES"][0], title).encode()
            for title in EDITS["TITLES"]
        ]
        probe = EDITS["board_probe"]
    else:
        sources = [RELOAD["source"](value) for value in (False, True)]
        probe = RELOAD["probe"]
    target = root / "app.py"
    target.write_bytes(sources[0])
    report = {
        "load_average": os.getloadavg(),
        "source_sha256": [hashlib.sha256(s).hexdigest() for s in sources],
    }
    if board:
        subprocess.run(
            [sys.executable, "-B", "-c", EDITS["SEED"]],
            cwd=root,
            check=True,
            timeout=15,
        )
        report["before"] = EDITS["rows"](root)
    cpu = COMMON["cpu_ns"]()
    with RELOAD["supervisor"](root) as (child, port):
        if probe(port, False) != "correct":
            raise RuntimeError("Initial response failed")
        start = time.perf_counter_ns()
        snapshots = [checkpoint(child.pid, start)]
        for i, pause in enumerate(pauses):
            if schedule is None:
                result = EDITS["save"](
                    target, sources[i % 2 == 0], child, port, probe, i % 2 == 0, pause
                )
            else:
                due = start + schedule[i + 1]["ns"]
                time.sleep(max(0, (due - time.perf_counter_ns()) / 1e9))
                result = {"outcome": probe(port, False)}
            if result["outcome"] != "correct":
                raise RuntimeError("Incorrect response")
            row = checkpoint(child.pid, start)
            previous = snapshots[-1]["worker"]
            if schedule is None:
                if not gone(previous):
                    raise RuntimeError("Previous worker survived a verified save")
            elif identity(previous) != identity(row["worker"]):
                raise RuntimeError("Unexpected idle replacement")
            snapshots.append(row | {"probe": result})
        time.sleep(5)
        quiet = checkpoint(child.pid, start)
        if identity(quiet["worker"]) != identity(snapshots[-1]["worker"]):
            raise RuntimeError("Worker replaced during cooldown")
    report["cpu_ns"] = COMMON["cpu_ns"]() - cpu
    if child.returncode != 0 or not gone(quiet["worker"]):
        raise RuntimeError("Supervisor failed to shut down cleanly")
    if board:
        report["after"] = EDITS["rows"](root)
        if report["before"] != report["after"]:
            raise RuntimeError("Persisted records changed")
    return report | {"checkpoints": snapshots, "quiet": quiet, "clean_exit": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--samples", type=int, default=100)
    args = parser.parse_args()
    if args.samples < 1 or sys.platform != "linux":
        parser.error("Use Linux and at least one edit")
    for key in list(os.environ):
        if key.startswith(("HUG_", "PYTHON")):
            del os.environ[key]
    env = COMMON["environment"]()
    del env["commands"], env["expected_stdout"]
    env["ticks_per_second"] = os.sysconf("SC_CLK_TCK")
    env["drivers"] = {
        name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
        for name in (
            "reload_retention.py",
            "reload_edits.py",
            "reload.py",
            "compare.py",
        )
    }
    rng = random.Random(315)
    pauses = [rng.randint(20, 220) for _ in range(args.samples)]
    report = {"environment": env}
    for name in ("shipping", "board"):
        schedule = None
        for arm in ("edits", "control"):
            with tempfile.TemporaryDirectory() as root:
                row = trial(Path(root), name == "board", pauses, schedule)
            schedule = row["checkpoints"]
            report.setdefault(name, {})[arm] = row
            print(name, arm, len(schedule) - 1, row["cpu_ns"], flush=True)
            args.output.write_bytes(gzip.compress(json.dumps(report).encode(), mtime=0))


if __name__ == "__main__":
    main()

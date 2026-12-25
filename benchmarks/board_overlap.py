"""A bounded, local, single-worker check for overlapping board writes."""

import argparse
import asyncio
import gzip
import hashlib
import json
import math
import os
import platform
import runpy
import sqlite3
import sys
import sysconfig
import tempfile
import zipfile
from collections import Counter
from importlib import metadata
from pathlib import Path
from types import SimpleNamespace

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)

HERE = Path(__file__).resolve().parent
HTML = runpy.run_path(str(HERE / "board_html.py"))
WRITES = runpy.run_path(str(HERE / "html_writes.py"))
BOARD = HTML["BOARD"]
# Do not write timing records during a callback. One worker emits ticket
# numbers and timestamps at normal shutdown. No header, email or text leaves
# the disposable folder.
PROBE = """
from functools import wraps
from pathlib import Path
from time import perf_counter_ns
import json

_trace = []
_original = create_post

@wraps(_original)
def create_post(email, text):
    started = perf_counter_ns()
    try:
        return _original(email, text)
    finally:
        ended = perf_counter_ns()
        ticket = int(email.removeprefix("writer-s").partition("@")[0])
        _trace.append((ticket, started, ended))

@hug.lifespan
def _record():
    yield
    Path("intervals.json").write_text(json.dumps(_trace))
"""


def overlap(intervals):
    """Count participants, not pairs. Treat touching intervals as disjoint."""
    events = []
    for start, end in intervals:
        if type(start) is not int or type(end) is not int or not 0 <= start < end:
            raise ValueError("Invalid timing interval")
        events.extend(((start, 1), (end, -1)))
    peak = active = participants = 0
    shared = False
    for _, change in sorted(events):
        if change == 1 and active:
            participants += 1 if shared else 2
            shared = True
        active += change
        peak = max(peak, active)
        if not active:
            shared = False
    return {"peak": peak, "overlapping": participants}


def percentiles(intervals):
    durations = sorted(end - start for start, end in intervals)
    return {
        f"p{p}_ms": durations[math.ceil(len(durations) * p / 100) - 1] / 1e6
        for p in (50, 95, 99)
        if len(durations) >= 100 / (100 - p)
    }


def summarize(run):
    samples, rate = run["samples"], run["rate"]
    if rate <= 0 or not samples or len(samples) != rate * run["seconds"]:
        raise ValueError("Wrong scheduled ticket count")
    calls = Counter()
    spans = []
    for ticket, start, end in run["callbacks"]:
        if type(ticket) is not int or not 0 <= ticket < len(samples):
            raise ValueError("Unknown callback ticket")
        calls[ticket] += 1
        spans.append((start, end))
    requests = []
    completed = []
    verification = []
    acknowledged = set()
    outcomes = Counter()
    for i, sample in enumerate(samples):
        status = sample[2] if sample is not None else "dropped"
        outcomes[status] += 1
        if status in ("dropped", "slot_retired"):
            continue
        delay, elapsed, _ = sample
        due = i * 10**9 // rate
        requests.append((due + delay, due + delay + elapsed))
        if status == "ok":
            acknowledged.add(i)
            completed.append((due, due + delay + elapsed))
            body = run["body_ns"][i]
            if not delay <= body <= delay + elapsed:
                raise ValueError("Body arrival outside request")
            verification.append((body, delay + elapsed))
    commits = Counter(run["commits"])
    return {
        "outcomes": dict(outcomes),
        "requests": overlap(requests),
        "callbacks": overlap(spans),
        "callback_time": percentiles(spans),
        "scheduled_to_verified": percentiles(completed),
        "verify_time": percentiles(verification),
        "acknowledged_missing": len(acknowledged - commits.keys()),
        "unconfirmed_commits": len(commits.keys() - acknowledged),
        "duplicate_commits": commits.total() - len(commits),
        "clean": len(acknowledged) == len(samples)
        and commits == calls == Counter(acknowledged),
    }


async def trial(root, rate, seconds, writers, cpus):
    tokens = HTML["stage"](root, "hug")[:2]
    HTML["members"](root, tokens)
    with (root / "app.py").open("a", encoding="utf-8") as app:
        app.write(PROBE)
    args = SimpleNamespace(
        rate=rate, seconds=seconds, connections=writers, server_cpus=cpus
    )
    async with BOARD["server"]("hug", root, args, HTML["BINARY"], html=True) as (
        client,
        origin,
        process,
    ):
        report = await WRITES["writes"](
            client, origin, process, args, tokens, root, "seconds"
        )
    # Reopen the database after worker shutdown, including any late commits.
    WRITES["finalize"](report, root)
    lookup = {WRITES["draft"](i, "seconds"): i for i in range(rate * seconds)}
    commits = sorted(lookup.get(key, -1) for key in WRITES["snapshot"](root).elements())
    trace = json.loads((root / "intervals.json").read_text())
    zero = min((start for _, start, _ in trace), default=0)
    run = {
        "rate": rate,
        "seconds": seconds,
        "writers": writers,
        "samples": report["samples"],
        "body_ns": [sample[0] if sample else None for sample in report["body_samples"]],
        "server_cpu_ms_per_success": report["cpu_ms_per_success"],
        "duration_ns": report["duration_ns"],
        "callbacks": sorted((i, start - zero, end - zero) for i, start, end in trace),
        "commits": commits,
        "audit": report["audit"],
        "dispatch_delay": report["dispatch_delay"],
    }
    run["summary"] = summarize(run)
    return run


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def provenance(wheel):
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        if not (
            "hug/_native.abi3.so" in names
            and "hug/store.py" in names
            and any(n.endswith(".data/scripts/hug") for n in names)
        ):
            raise ValueError("Expected a Linux Hug wheel")
        for name in archive.namelist():
            if name.endswith(".data/scripts/hug"):
                installed = HTML["BINARY"]
            elif name.startswith("hug/") and name.endswith((".py", ".so")):
                installed = Path(sysconfig.get_path("platlib")) / name
            else:
                continue
            if archive.read(name) != installed.read_bytes():
                raise ValueError("Installed Hug does not match supplied wheel")
    return {
        "wheel": digest(wheel),
        "version": metadata.version("hug"),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "client": {name: metadata.version(name) for name in ("aiohttp", "psutil")},
        "client_cpus": sorted(os.sched_getaffinity(0)),
        "sources": {
            p.resolve().relative_to(HERE.parent).as_posix(): digest(p)
            for p in (
                Path(__file__),
                BOARD["BOARD"],
                HERE / "board_html.py",
                HERE / "html_writes.py",
                HERE / "http.py",
                HERE / "html_oracle.py",
                HERE / "html_project.py",
                HERE / "board.py",
            )
        },
    }


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--server-cpus", type=int, nargs="+", required=True)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if not sys.flags.isolated or args.output.exists():
        parser.error("Run with python -I and a fresh destination")
    info = provenance(args.wheel)
    info["server_cpus"] = args.server_cpus
    rates = [650] if args.smoke else [50, 400, 600]
    runs = []
    for repeat in range(1 if args.smoke else 3):
        for rate in rates[repeat:] + rates[:repeat]:
            with tempfile.TemporaryDirectory() as directory:
                run = await trial(
                    Path(directory) / "trial",
                    rate,
                    1 if args.smoke else 2,
                    8,
                    args.server_cpus,
                )
            print(rate, run["summary"], flush=True)
            runs.append(run)
    data = json.dumps({"metadata": info, "runs": runs}, separators=(",", ":")).encode()
    with args.output.open("xb") as output:
        output.write(gzip.compress(data, mtime=0))
    if not all(run["summary"]["clean"] and run["audit"]["clean"] for run in runs):
        raise SystemExit("Unclean write trial. Inspect the saved report.")
    if not any(run["summary"]["callbacks"]["overlapping"] for run in runs):
        raise SystemExit("No overlapping writes observed.")


if __name__ == "__main__":
    asyncio.run(main())

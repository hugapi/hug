"""Reconcile client, application and profile evidence under matched overload."""

import argparse
import gzip
import hashlib
import json
import os
import re
import runpy
import signal
import socket
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
VERIFY = runpy.run_path(str(HERE / "verify_sustained.py"))
require = VERIFY["require"]
CAPACITY = VERIFY["CAPACITY"]
MODES = ["profile", "export"]


def timed(source):
    """Keep one bounded set of Python measurements in each existing audit."""
    for anchor, change in [
        ("committed = []", "committed = []\ntimes = []"),
        (
            "    with lock:\n        started.append(ticket)",
            "    begin = time.monotonic_ns()\n    with lock:\n        started.append(ticket)",
        ),
        (
            "        committed.append(ticket)",
            "        committed.append(ticket)\n        times.append([ticket, time.monotonic_ns() - begin])",
        ),
        (
            "        if keep:",
            "        measured = sorted(times)\n        times.clear()\n        if keep:",
        ),
        ('"committed": done,', '"committed": done, "application_ns": measured,'),
    ]:
        if source.count(anchor) != 1:
            raise ValueError("Review the changed retention fixture")
        source = source.replace(anchor, change)
    return source


def counters(line):
    _, _, method, path, rest = line.split(maxsplit=4)
    stats = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", rest.split(" total[")[0])}
    counts = {k: int(v) for k, v in re.findall(r"(\w+)\[n=(\d+)", rest)}
    return method, path, stats, counts


def verify(arm, options):
    disconnect = options["disconnect"]
    rounds = options["rounds"]
    held = rounds * CAPACITY
    offered = options["rate"] * options["seconds"]
    denied = rounds * offered // 3
    worker = arm["worker"]
    require(arm["exited"] and len(arm["cycles"]) == rounds, "worker cleanup")
    for n, cycle in enumerate(arm["cycles"]):
        require(cycle["errors"] == 0, "probe failures")
        VERIFY["routes"](cycle["samples"], cycle["load"], offered)
        audit = cycle["audit"]
        ids = list(range(n * CAPACITY, (n + 1) * CAPACITY))
        require(
            audit["worker"] == worker
            and audit["history"] == [0, 0]
            and audit["started"] == audit["committed"] == ids
            and [k for k, _ in audit["application_ns"]] == ids
            and all(ns > 0 for _, ns in audit["application_ns"]),
            "handler audit",
        )
        require(
            cycle["held"]
            == {
                "offered": CAPACITY,
                "confirmed_by_http": CAPACITY - disconnect,
                "disconnected": disconnect,
                "verified_commits": CAPACITY,
            },
            "client confirmation",
        )
    final = arm["final"]
    require(
        final["worker"] == worker
        and final["started"] == final["committed"] == final["application_ns"] == [],
        "late activity",
    )
    lines = [counters(line) for line in arm["reports"]]
    # Concurrent routes can emit their terminal lines in a different order.
    lines.sort(key=lambda row: (row[0], row[1], row[2]["requests"]))
    if arm["mode"] == "export":
        snapshots = sorted(
            arm["export"],
            key=lambda row: (row["method"], row["route"], row["requests"]),
        )
        for row, (method, path, stats, counts) in zip(snapshots, lines, strict=True):
            require(
                row["version"] == 1
                and (row["method"], row["route"]) == (method, path)
                and all(row[k] == v for k, v in stats.items())
                and {k: v["n"] for k, v in row["stages"].items()} == counts,
                "export parity",
            )
    else:
        require(arm["mode"] == "profile" and not arm["export"], "profile control")
    latest = {(m, p): (stats, counts) for m, p, stats, counts in lines}
    expected = {
        ("POST", "/write"): (held, denied),
        ("GET", "/quote"): (rounds, denied),
        ("GET", "/audit"): (rounds + 2, 0),
    }
    require(latest.keys() == expected.keys(), "profile routes")
    for key, (callbacks, refusals) in expected.items():
        stats, counts = latest[key]
        observed = [s["requests"] for m, p, s, _ in lines if (m, p) == key]
        n = stats["requests"]
        # A detached callback may update a final power-of-two snapshot.
        milestones = [1 << i for i in range(n.bit_length())]
        require(
            observed == [*milestones, n]
            or (milestones[-1] == n and observed == milestones),
            "report milestones",
        )
        lost = stats["abandoned"]
        require(
            stats["requests"] == counts["total"] == callbacks + refusals - lost
            and stats["refused"] == stats["capacity_refused"] == refusals
            and stats["unknown_writes"] == lost
            and lost <= (disconnect * rounds if key[0] == "POST" else 0)
            and stats["active"]
            == stats["queued"]
            == stats["deadlines"]
            == stats["queue_cancelled"]
            == 0
            and counts["callback"] == callbacks
            and counts.get("queue_wait", 0) == stats["queue_expired"] <= refusals,
            f"terminal outcomes {key}",
        )
    require(latest["POST", "/write"][0]["peak"] == CAPACITY, "saturation")


def trial(root, retention, options, mode):
    load = retention["LOAD"]
    profile = load["PROFILE"]
    (root / "app.py").write_text(timed(retention["APP"]))
    (root / "public").mkdir()
    (root / "public/site.css").write_bytes(load["CSS"])
    with socket.socket() as listener, ThreadPoolExecutor(load["CLIENTS"]) as pool:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        (root / "port").write_text(str(listener.getsockname()[1]))
        command = [profile["HUG"], *profile["COMMANDS"][mode]]
        with load["SUPERVISOR"](root, command=command, shutdown=signal.SIGINT) as (
            child,
            port,
        ):
            worker = child.pid
            retention["check_audit"](port, worker, 0, False)

            def sample():
                return retention["snapshot"](worker)

            args = SimpleNamespace(**options)
            cycles = [
                retention["cycle"](
                    pool,
                    port,
                    worker,
                    listener,
                    args,
                    n,
                    False,
                    duration=args.seconds,
                    sample=sample,
                )
                for n in range(1, args.rounds + 1)
            ]
            final = retention["check_audit"](
                port, worker, args.rounds, False, after_quiet=True
            )
    raw = (root / "err").read_text()
    require("export " not in raw, "export error")
    path = root / "samples.jsonl"
    return {
        "mode": mode,
        "worker": worker,
        "exited": child.returncode == 0 and not Path(f"/proc/{worker}").exists(),
        "cycles": cycles,
        "final": final,
        "reports": [
            line
            for line in raw.splitlines()
            if line.startswith(("hug profile POST ", "hug profile GET "))
        ],
        "export": [json.loads(line) for line in path.read_text().splitlines()]
        if path.exists()
        else [],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--seconds", type=int, default=1)
    args = parser.parse_args()
    if args.verify:
        with gzip.open(args.output) as stream:
            report = json.load(stream)
    else:
        if not 1 <= args.rounds <= 60 or not 1 <= args.seconds <= 60:
            parser.error("Use 1 to 60 rounds and seconds")
        retention = runpy.run_path(str(HERE / "retention.py"))
        profile = retention["LOAD"]["PROFILE"]
        options = {
            "rounds": args.rounds,
            "seconds": args.seconds,
            "rate": 30,
            "idle": 1,
            "disconnect": 8,
        }
        hashes = retention["fingerprints"]()
        env = profile["environment"](MODES)
        env["load_before"] = os.getloadavg()
        trials = []
        for mode in MODES[::-1] if args.reverse else MODES:
            with tempfile.TemporaryDirectory() as root:
                trials.append(trial(Path(root), retention, options, mode))
        env["load_after"] = os.getloadavg()
        require(hashes == retention["fingerprints"](), "changed installation")
        hashes["experiment"] = profile["digest"](__file__)
        hashes["fixture"] = hashlib.sha256(timed(retention["APP"]).encode()).hexdigest()
        report = {
            "options": options,
            "trials": trials,
            "sha256": hashes,
            "environment": env,
        }
        with (
            args.output.open("xb") as out,
            gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as stream,
        ):
            stream.write(json.dumps(report, separators=(",", ":")).encode())
    require(
        sorted(t["mode"] for t in report["trials"]) == sorted(MODES), "matched modes"
    )
    for arm in report["trials"]:
        verify(arm, report["options"])
        print(arm["mode"], "verified")


if __name__ == "__main__":
    main()

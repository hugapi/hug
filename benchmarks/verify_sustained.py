"""Reconcile sustained.py client outcomes, worker audits, samples and counters."""

import argparse
import hashlib
import json
import math
import re
import runpy
from pathlib import Path

BASE = runpy.run_path(str(Path(__file__).with_name("verify_retention.py")))
require, integer = BASE["require"], BASE["integer"]
CAPACITY = BASE["CAPACITY"]


def routes(rows, counts, requests):
    require(len(rows) == requests, "scheduled sample count")
    require(set(counts) == {"quote", "asset", "write"}, "scheduled routes")
    for index, (route, outcome, lag, elapsed) in enumerate(rows):
        require(route == ("quote", "asset", "write")[index % 3], "route order")
        require(outcome == ("ok" if route == "asset" else "refusal"), "response")
        require(integer(lag) and integer(elapsed, lag), "sample interval")
    for route in ("quote", "asset", "write"):
        elapsed = sorted(r[3] for r in rows if r[0] == route)
        total = len(elapsed)
        timing = {"max": elapsed[-1]}
        for p in (50, 95, 99):
            if total >= 100 / (100 - p):
                timing[f"p{p}"] = elapsed[math.ceil(total * p / 100) - 1]
        expected = "ok" if route == "asset" else "refusal"
        require(
            counts[route]
            == {"offered": total, "outcomes": {expected: total}, "latency_ns": timing},
            "route summary",
        )


def counters(records, rounds, refused, warm):
    expected = {
        "/write": (CAPACITY * rounds, refused),
        "/quote": (warm + rounds, refused),
        "/audit": (rounds + 3, 0),
    }
    require({r["route"] for r in records} == set(expected), "profile routes")
    summary = {}
    for route, (calls, denied) in expected.items():
        entries = [r for r in records if r["route"] == route]
        requests = calls + denied
        milestones = [1 << i for i in range(requests.bit_length()) if 1 << i < requests]
        require(
            [e["requests"] for e in entries] == [*milestones, requests],
            "export sequence",
        )
        for row in entries:
            require(
                row["method"] == ("POST" if route == "/write" else "GET")
                and row["version"] == 1,
                "method",
            )
            require(
                integer(row["queued"], 0, row["queue_peak"])
                and integer(row["queue_peak"], 0, 8),
                "queue size",
            )
            require(
                integer(row["active"], 0, row["peak"])
                and integer(row["peak"], 0, CAPACITY),
                "active calls",
            )
            require(
                all(
                    row[k] == 0
                    for k in (
                        "abandoned",
                        "deadlines",
                        "queue_cancelled",
                        "unknown_writes",
                    )
                ),
                "cancellation",
            )
            for stage in row["stages"].values():
                require(
                    integer(stage["n"]) and stage["window"] == min(stage["n"], 1024),
                    "stage window",
                )
        last = entries[-1]
        require(
            last["active"] == last["queued"] == 0 and last["refused"] == denied,
            "final admission",
        )
        stages = last["stages"]
        require(
            stages["callback"]["n"] == calls and stages["total"]["n"] == requests,
            "callback accounting",
        )
        expired = last["queue_expired"]
        require(
            integer(expired, 0, denied)
            and stages.get("queue_wait", {}).get("n", 0) == expired,
            "queue exits",
        )
        if route == "/write":
            require(last["peak"] == CAPACITY, "saturation")
        summary[route] = {
            "requests": requests,
            "callbacks": calls,
            "refused": denied,
            "expired": expired,
            "queue_peak": last["queue_peak"],
            "callback": stages["callback"],
        }
    return summary


def verify_trial(arm, options, mode):
    worker = arm["worker_pid"]
    launcher = arm["launcher_pid"]
    dev = options["dev"]
    rounds = options["rounds"]
    require(arm["mode"] == mode and len(arm["rounds"]) == rounds, "arm")
    require(
        integer(worker, 1)
        and integer(launcher, 1)
        and (launcher != worker) == dev
        and arm["worker_exited"] is True,
        "worker exit",
    )
    warm = options["rate"]
    for key in ("quote", "asset"):
        record = arm["warmup"][key]
        require(
            record["offered"] == warm and record["outcomes"] == {"ok": warm}, "warmup"
        )
    points = [arm["warm"]]
    for n, period in enumerate(arm["rounds"], 1):
        require(period["round"] == n and integer(period["recovery_ns"], 1), "recovery")
        require(period["errors"] == 0, "unexpected outcomes")
        require(
            period["full"]["time_ns"] - period["during"][0]["time_ns"]
            >= (options["seconds"] - 0.1) * 1e9,
            "sustained duration",
        )
        require(
            period["idle"]["time_ns"] - period["drained"]["time_ns"]
            >= options["idle"] * 1e9,
            "idle duration",
        )
        require(
            period["held"]
            == {
                "offered": CAPACITY,
                "confirmed_by_http": CAPACITY,
                "verified_commits": CAPACITY,
                "disconnected": 0,
            },
            "held outcomes",
        )
        BASE["audit"](
            period["audit"],
            worker,
            list(range((n - 1) * CAPACITY, n * CAPACITY)),
            n * CAPACITY if mode == "growing" else 0,
        )
        routes(period["samples"], period["load"], warm * options["seconds"])
        require(len(period["during"]) == options["seconds"], "load snapshot count")
        points.extend(period["during"])
        points.extend(period[k] for k in ("full", "drained", "idle"))
    BASE["audit"](
        arm["after_quiet"], worker, [], rounds * CAPACITY if mode == "growing" else 0
    )
    require(len(arm["quiet"]) == options["tail"], "cooldown")
    points.extend(arm["quiet"])
    previous = 0
    for point in points:
        require(
            integer(point["time_ns"], previous + 1, arm["elapsed_ns"]), "snapshot time"
        )
        previous = point["time_ns"]
        require(
            point["children"] == ([worker] if dev else [])
            and point["grandchildren"] == [],
            "process tree",
        )
        require((point["supervisor"] is not None) == dev, "supervisor presence")
        for pid in ("worker", "supervisor") if dev else ("worker",):
            for field in ("rss_kib", "private_kib", "anonymous_kib", "fds", "threads"):
                require(integer(point[pid][field], 1), field)
    require(
        points[-1]["time_ns"] - arm["rounds"][-1]["idle"]["time_ns"]
        >= options["tail"] * 1e9,
        "cooldown duration",
    )
    cooled = points[-1]["worker"]
    require(cooled["fds"] <= points[0]["worker"]["fds"], "descriptors after cooldown")
    probes = rounds * warm * options["seconds"]
    if dev:
        require(arm["export"] == [], "unrequested export")
    if options.get("disk"):
        stored = arm["storage"]
        require(dev and stored["journal"] == "delete", "SQLite control")
        require(
            all(integer(ticket) for ticket in stored["tickets"])
            and sorted(stored["tickets"]) == list(range(rounds * CAPACITY)),
            "reopened SQLite rows",
        )
    else:
        require(arm.get("storage") is None, "unexpected disk state")
    return {
        "mode": mode,
        "probes": probes,
        "assets": probes // 3,
        "refused": 2 * probes // 3,
        "held_writes": rounds * CAPACITY,
        "disk_rows": len(arm["storage"]["tickets"]) if options.get("disk") else 0,
        "samples": len(points),
        "rss_peak_kib": max(p["worker"]["rss_kib"] for p in points),
        "rss_idle_kib": [r["idle"]["worker"]["rss_kib"] for r in arm["rounds"]],
        "rss_quiet_kib": cooled["rss_kib"],
        "threads_quiet": cooled["threads"],
        "profile": {} if dev else counters(arm["export"], rounds, probes // 3, warm),
    }


def verify(report):
    options = report["options"]
    require(
        options["rate"] == 150
        and options["idle"] == 2
        and options["disconnect"] == 0
        and options["clients"] == 32,
        "load options",
    )
    require(type(options["dev"]) is bool and type(options["smoke"]) is bool, "mode")
    shape = (
        (1, 2, 2)
        if options["smoke"]
        else ((3, 20, 15) if options["dev"] else (6, 60, 30))
    )
    require(
        (options["rounds"], options["seconds"], options["tail"]) == shape, "duration"
    )
    command = (
        {"dev": ["hug", "dev", "app.py"]}
        if options["dev"]
        else {"export": ["hug", "profile", "app.py", "--export", "counts.jsonl"]}
    )
    require(report["environment"]["commands"] == command, "worker command")
    hashes = report["sha256"]
    for key in ("wheel", "binary", "extension", "fixture", "driver"):
        require(re.fullmatch("[0-9a-f]{64}", hashes[key]), key)
    require(
        {"compare.py", "profile.py", "retention.py", "reload.py", "overload.py"}
        <= hashes["helpers"].keys(),
        "helper manifest",
    )
    require(
        any(
            name.startswith("_native.") and digest == hashes["extension"]
            for name, digest in hashes["installed_files"].items()
        ),
        "native module",
    )
    manifest = hashlib.sha256(
        json.dumps(hashes["installed_files"], sort_keys=True).encode()
    ).hexdigest()
    require(manifest == hashes["package_manifest"], "manifest")
    arms = report["trials"]
    require(
        len(arms) == 2 and arms[0]["worker_pid"] != arms[1]["worker_pid"],
        "independent workers",
    )
    return [
        verify_trial(arm, options, mode)
        for arm, mode in zip(arms, ("bounded", "growing"), strict=True)
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    print(json.dumps(verify(BASE["read"](parser.parse_args().report)), indent=2))

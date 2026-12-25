"""Reconcile two opposite-order reports from retention.py without running Hug."""

import argparse
import gzip
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

CAPACITY = 16


def require(ok, label):
    if not ok:
        raise ValueError(f"Inconsistent {label}")


def integer(value, low=0, high=math.inf):
    return type(value) is int and low <= value <= high


def metadata(report):
    env, hashes, options = (report[k] for k in ("environment", "sha256", "options"))
    for name, lo, hi in [
        ("rounds", 1, 300),
        ("rate", 3, 500),
        ("disconnect", 0, 15),
        ("idle", 1, 60),
        ("tail", 1, 300),
    ]:
        require(integer(options[name], lo, hi), name)
    require(type(options["growing_first"]) is bool, "trial order")
    require(env["commands"] == {"dev": ["hug", "dev", "app.py"]}, "command")
    for key in ("python", "platform", "hug", "protocol", "cpu"):
        require(isinstance(env[key], str) and env[key], key)
    require(
        len(env["loadavg"]) == 3
        and all(
            type(v) in (float, int) and math.isfinite(v) and v >= 0
            for v in env["loadavg"]
        ),
        "load averages",
    )
    affinity = env["affinity"]
    require(
        integer(env["logical_cpus"], 1)
        and affinity
        and all(integer(cpu) for cpu in affinity)
        and len(set(affinity)) == len(affinity),
        "CPU metadata",
    )
    files = hashes["installed_files"]
    manifest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    require(hashes["package_manifest"] == manifest, "package manifest")
    require(
        "__init__.py" in files
        and "_worker.py" in files
        and any(
            name.startswith("_native.") and value == hashes["extension"]
            for name, value in files.items()
        ),
        "installed package",
    )
    for key in ("wheel", "binary", "extension", "driver", "fixture"):
        require(re.fullmatch("[0-9a-f]{64}", hashes[key]), key)
    helpers = hashes["helpers"]
    require(
        {"profile.py", "overload.py", "reload.py", "compare.py"} <= helpers.keys(),
        "driver helpers",
    )
    for group in (files, helpers):
        for name, digest in group.items():
            require(re.fullmatch("[0-9a-f]{64}", digest), name)


def audit(record, worker, tickets, retained):
    require(integer(record["worker"], 1) and record["worker"] == worker, "worker PID")
    for key, expected in [
        ("started", tickets),
        ("committed", tickets),
        ("history", [retained, retained]),
    ]:
        require(record[key] == expected and all(map(integer, record[key])), key)
    require(integer(record["list_bytes"], 1), "audit list bytes")


def trial(run, options, mode, totals):
    require(run["mode"] == mode, "trial order")
    elapsed = run["elapsed_seconds"]
    require(
        type(elapsed) in (int, float)
        and math.isfinite(elapsed)
        and elapsed >= options["rounds"] * options["idle"] + options["tail"],
        "elapsed time",
    )
    require(len(run["rounds"]) == options["rounds"], "round count")
    require(len(run["quiet"]) == options["tail"], "quiet tail")
    worker = run["after_quiet"]["worker"]
    retained = options["rounds"] * CAPACITY if mode == "growing" else 0
    dropped = options["disconnect"]
    counts = {
        "offered": CAPACITY,
        "confirmed_by_http": CAPACITY - dropped,
        "disconnected": dropped,
        "verified_commits": CAPACITY,
    }
    snapshots = [run["warm"], *run["quiet"]]
    for n, cycle in enumerate(run["rounds"], 1):
        require(integer(cycle["round"]) and cycle["round"] == n, "round number")
        end = n * CAPACITY
        expected_history = end if mode == "growing" else 0
        audit(
            cycle["audit"], worker, list(range(end - CAPACITY, end)), expected_history
        )
        require(
            cycle["held"] == counts and all(map(integer, cycle["held"].values())),
            "held writes",
        )
        totals.update(cycle["held"])
        routes = ("quote", "asset", "write")
        require(cycle["load"].keys() == set(routes), "routes")
        for offset, route in enumerate(routes):
            row = cycle["load"][route]
            offered = len(range(offset, options["rate"], len(routes)))
            outcome = "ok" if route == "asset" else "refusal"
            require(
                integer(row["offered"])
                and row["offered"] == offered
                and row["outcomes"] == {outcome: offered}
                and integer(row["outcomes"][outcome]),
                f"{route} outcomes in round {n}",
            )
            totals[route + ("_ok" if route == "asset" else "_refused")] += offered
        snapshots.extend(cycle[k] for k in ("full", "drained", "idle"))
    audit(run["after_quiet"], worker, [], retained)
    for point in snapshots:
        for key in (
            "VmRSS",
            "VmHWM",
            "rss_kib",
            "private_kib",
            "anonymous_kib",
            "fds",
            "threads",
        ):
            require(integer(point[key], 1), key)
    last = run["quiet"][-1]
    return {
        "mode": mode,
        "worker": worker,
        "warm_rss_kib": run["warm"]["rss_kib"],
        "quiet_rss_kib": last["rss_kib"],
        "quiet_fds": last["fds"],
        "quiet_threads": last["threads"],
        "list_bytes": run["after_quiet"]["list_bytes"],
    }


def verify(first, second):
    for report in (first, second):
        metadata(report)
    require(first["sha256"] == second["sha256"], "artifact or driver hashes")
    options = first["options"]
    require(
        second["options"] == dict(options, growing_first=not options["growing_first"]),
        "paired options",
    )
    env = dict(first["environment"])
    env.pop("loadavg")
    require(
        second["environment"] == dict(env, loadavg=second["environment"]["loadavg"]),
        "paired environments",
    )
    runs = []
    totals = Counter()
    for report in (first, second):
        modes = ["bounded", "growing"]
        if report["options"]["growing_first"]:
            modes.reverse()
        for run, mode in zip(report["trials"], modes, strict=True):
            runs.append(trial(run, options, mode, totals))
    require(len({run["worker"] for run in runs}) == 4, "distinct worker PIDs")
    return {
        "wheel": first["sha256"]["wheel"],
        "environment": env,
        "options": {k: v for k, v in options.items() if k != "growing_first"},
        "totals": totals,
        "trials": runs,
        "cautions": [
            "Disconnected commits are app audit entries without HTTP confirmation.",
            "PIDs identify observed audits only. Finite idle samples cannot establish leak freedom.",
            "RSS covers the whole worker. List bytes exclude their elements and allocator overhead.",
            "Route summaries omit individual timings, warmup and recovery probes.",
            "Matching recorded digests alone cannot authenticate artifacts.",
        ],
    }


def read(path):
    with (gzip.open if path.suffix == ".gz" else open)(
        path, "rt", encoding="utf-8"
    ) as source:
        return json.load(source, object_pairs_hook=unique_keys)


def unique_keys(items):
    obj = dict(items)
    require(len(obj) == len(items), "JSON (duplicate field)")
    return obj


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs=2, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(*map(read, args.reports)), indent=2))
    except (
        KeyError,
        AttributeError,
        TypeError,
        ValueError,
        OSError,
        EOFError,
        OverflowError,
    ) as exc:
        parser.error(str(exc))

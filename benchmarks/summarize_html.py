"""Validate paired board_html reports and print JSON medians for each workload.

Supply one JSON or JSON.gz file per workload from the same experiment. Exit 1
preserves counts for a failed trial. Exit 2 means the data cannot be reconciled.
"""

import argparse
import gzip
import json
import math
import re
from collections import Counter
from pathlib import Path
from statistics import median

SERVERS = ("hug", "uvicorn")
PREFLIGHT = {"pages": 11, "fragments": 11, "keyboard": True, "restart": True}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON key")
    return result


def load(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        return json.load(stream, object_pairs_hook=unique)


def natural(x):
    return type(x) is int and x >= 0


def percentiles(times):
    values = sorted(times)
    return {
        f"p{p}_ms": values[math.ceil(len(values) * p / 100) - 1] / 1e6
        for p in (50, 95, 99)
        if len(values) >= 100 / (100 - p)
    }


def check_audit(audit, counts):
    unsent = counts["dropped"] + counts["slot_retired"]
    ok = counts["ok"]
    uncertain = counts.total() - ok - unsent
    require(
        all(natural(v) for k, v in audit.items() if k != "clean"), "Bad write counts"
    )
    require(
        (audit["confirmed"], audit["unsent"], audit["uncertain"])
        == (ok, unsent, uncertain),
        "Inconsistent write counts",
    )
    missing, late = audit["confirmed_missing"], audit["uncertain_committed"]
    unexpected = audit["unexpected"] + audit["duplicates"]
    require(
        missing <= ok
        and late <= uncertain
        and audit["committed"] == ok - missing + late + unexpected,
        "Wrong commit count",
    )
    clean = not (unsent or uncertain or missing or unexpected)
    require(audit["clean"] is clean, "Inconsistent commit verdict")
    return clean


def check_phase(data, phase, options):
    writing = options["measure"] == "write"
    length = "warmup" if phase == "warmup" else "seconds"
    count = options[length] * options["rate"] * (2 if phase == "replay" else 1)
    require(
        len(data["samples"]) == len(data["body_samples"]) == count,
        "Incomplete schedule",
    )
    counts = Counter()
    totals, bodies, delays = [], [], []
    size = 0
    for ticket, body in zip(data["samples"], data["body_samples"], strict=True):
        if ticket is None:
            require(body is None, "Dropped ticket has a response")
            counts["dropped"] += 1
            continue
        delay, elapsed, status = ticket
        require(
            natural(delay)
            and natural(elapsed)
            and status != "dropped"
            and re.fullmatch(r"[A-Za-z0-9_]+", status),
            "Invalid ticket",
        )
        counts[status] += 1
        if body is not None:
            received, n = body
            require(
                natural(received)
                and natural(n)
                and delay <= received <= delay + elapsed,
                "Invalid response timing",
            )
        if status == "ok":
            require(body is not None and body[1] > 0, "Missing successful body")
            size += body[1]
            bodies.append(body[0])
            totals.append(delay + elapsed)
            delays.append(delay)
    require(
        all(natural(v) for v in data["outcomes"].values())
        and data["outcomes"] == dict(counts)
        and natural(data["successful_body_bytes"])
        and data["successful_body_bytes"] == size,
        "Incorrect totals",
    )
    for key, times in (
        ("body_total", bodies),
        ("total", totals),
        ("dispatch_delay", delays),
    ):
        require(data[key] == percentiles(times), "Incorrect latency percentiles")
    paired = options.get("matched_replay", False) and phase != "replay"
    require(("dispatch_to_body" in data) == paired, "Unexpected timing coverage")
    if paired:
        elapsed = (b - d for b, d in zip(bodies, delays, strict=True))
        require(
            data["dispatch_to_body"] == percentiles(elapsed),
            "Incorrect dispatch-to-body percentiles",
        )
    require(
        natural(data["duration_ns"]) and data["duration_ns"] >= options[length] * 10**9,
        "Short measurement",
    )
    if paired:
        require(
            all(
                ticket is None
                or index * 10**9 // options["rate"] + ticket[0] + ticket[1]
                <= data["duration_ns"]
                for index, ticket in enumerate(data["samples"])
            ),
            "Completion after the measured interval",
        )
    rss = data["rss_before_after"]
    require(len(rss) == 2 and all(natural(value) for value in rss), "Bad memory data")
    cpu = data["cpu_ms_per_success"]
    require(
        (not totals and cpu is None)
        or (totals and type(cpu) in (int, float) and math.isfinite(cpu) and cpu >= 0),
        "Bad CPU data",
    )
    if writing:
        require(
            data["phase"] == length and "all_verified" not in data, "Wrong write phase"
        )
        return check_audit(data["audit"], counts)
    require("audit" not in data and natural(data["client_cpu_ns"]), "Wrong read phase")
    clean = len(totals) == count
    require(data["all_verified"] is clean, "Incorrect read verdict")
    return clean


def aggregate(phases):
    counts = Counter()
    for phase in phases:
        counts.update(phase["outcomes"])
    size = sum(p["successful_body_bytes"] for p in phases)
    summary = {
        "tickets": counts.total(),
        "max_rss_at_phase_endpoints": max(max(p["rss_before_after"]) for p in phases),
        "median_server_cpu_ms_per_success": median(
            p["cpu_ms_per_success"] for p in phases
        )
        if all(p["cpu_ms_per_success"] is not None for p in phases)
        else None,
        "outcomes": dict(counts),
        "dropped": counts["dropped"],
        "errors": counts.total()
        - counts["ok"]
        - counts["dropped"]
        - counts["slot_retired"],
        "successful_body_bytes": size,
        "mean_bytes_per_success": size / counts["ok"] if counts["ok"] else None,
        "median_verified_per_second": median(
            p["outcomes"].get("ok", 0) * 1e9 / p["duration_ns"] for p in phases
        ),
    }
    # Never compute a median across a subset of runs with enough successes.
    metrics = ["body_total", "total", "dispatch_delay"]
    if "dispatch_to_body" in phases[0]:
        metrics.append("dispatch_to_body")
    for metric in metrics:
        summary[f"median_{metric}"] = {
            key: median(p[metric][key] for p in phases)
            for key in ("p50_ms", "p95_ms", "p99_ms")
            if all(key in p[metric] for p in phases)
        }
    if "audit" in phases[0]:
        summary["audit"] = {
            key: sum(p["audit"][key] for p in phases)
            for key in phases[0]["audit"]
            if key != "clean"
        }
    else:
        summary["median_client_cpu_cores"] = median(
            p["client_cpu_ns"] / p["duration_ns"] for p in phases
        )
    return summary


def check_matched(trial, options, server, index):
    # The driver reverses phase order independently of candidate order.
    first = ("uvicorn", "hug", "hug", "uvicorn")[index % 4]
    order = ["matched", "live"] if server == first else ["live", "matched"]
    require(trial["read_order"] == order, "Incorrect matched replay order")
    matched = trial["matched"]
    require(set(matched) == {"warmup", "fixed", "valid"}, "Incomplete matched replay")
    clean = True
    for name in ("warmup", "fixed"):
        live, replay = trial[name], matched[name]
        verified = check_phase(replay, name, options)
        if not verified or not live["all_verified"]:
            clean = False
            continue
        # Equal totals can hide responses paired to the wrong tickets.
        clean &= all(
            left[1] == right[1]
            for left, right in zip(
                live["body_samples"], replay["body_samples"], strict=True
            )
        )
    require(matched["valid"] is clean, "Incorrect matched replay verdict")
    return clean


def workload(report):
    options, runs = report["options"], report["runs"]
    kind = options["measure"]
    matched = "matched_replay" in options
    require(
        not matched or (options["matched_replay"] is True and kind == "full"),
        "Matched replay requires full pages",
    )
    require(
        kind in ("full", "fragment", "write")
        and options["browser"] is True
        and options["candidate"] is None,
        "Expected a paired HTML workload",
    )
    require(
        all(
            natural(options[k]) and options[k] > 0
            for k in ("warmup", "seconds", "repeat", "rate", "connections")
        )
        and options["connections"] <= 255,
        "Invalid schedule",
    )
    if matched and options.get("server_cpus") is not None:
        cpus = options["server_cpus"]
        affinity = report["provenance"]["environment"].get("affinity")
        require(
            cpus
            and affinity
            and all(map(natural, cpus))
            and set(cpus).isdisjoint(affinity),
            "Invalid server CPU assignment",
        )
    require(len(runs) == options["repeat"], "Incomplete pairs")
    require(
        report["preflight"] == dict.fromkeys(SERVERS, PREFLIGHT),
        "Missing browser checks",
    )
    result = {}
    for index, pair in enumerate(runs):
        require(set(pair) == set(SERVERS), "Missing candidate")
        if matched:
            expected_order = SERVERS[::-1] if index % 2 else SERVERS
            require(tuple(pair) == expected_order, "Incorrect candidate order")
    expected = ["warmup", "fixed"] if kind == "write" else ["warmup", "fixed", "replay"]
    for server in SERVERS:
        trials = [pair[server] for pair in runs]
        for index, trial in enumerate(trials):
            require(
                ("replay" in trial) == (kind != "write"), "Incorrect replay coverage"
            )
            require(all(name in trial for name in expected), "Incomplete trial")
            require(
                ("matched" in trial) == ("read_order" in trial) == matched,
                "Incorrect matched replay coverage",
            )
            valid = [check_phase(trial[name], name, options) for name in expected]
            if matched:
                valid.append(check_matched(trial, options, server, index))
            require(trial["valid"] is all(valid), "Incorrect trial verdict")
        result[server] = {
            key: aggregate([trial[key] for trial in trials]) for key in expected
        }
        if matched:
            result[server]["matched"] = {
                "valid": all(t["matched"]["valid"] for t in trials),
                "read_order": [t["read_order"] for t in trials],
                "warmup": aggregate([t["matched"]["warmup"] for t in trials]),
                "fixed": aggregate([t["matched"]["fixed"] for t in trials]),
            }
    clean = all(pair[s]["valid"] for pair in runs for s in SERVERS)
    require(report["valid"] is clean, "Incorrect report verdict")
    result["valid"] = clean
    result["double_rate_reads_verified"] = (
        None
        if kind == "write"
        else all(pair[s]["replay"]["all_verified"] for pair in runs for s in SERVERS)
    )
    return result


def summarize(reports):
    result = {}
    sources = None
    identity = None
    options = None
    for report in reports:
        current = {k: v for k, v in report["options"].items() if k != "measure"}
        provenance = report["provenance"]
        require(
            provenance["files"]
            and provenance["versions"]
            and provenance["environment"],
            "Missing provenance",
        )
        if sources is None:
            sources, options = provenance, current
        require(
            sources == provenance and options == current,
            "Mixed provenance or schedules",
        )
        kind = report["options"]["measure"]
        require(kind not in result, "Duplicate workload")
        result[kind] = workload(report)
        for pair in report["runs"]:
            applications = [pair[server]["app"] for server in SERVERS]
            seed = pair["hug"]["initial_database"]
            require(
                all(
                    re.fullmatch("[0-9a-f]{64}", value)
                    for value in [seed, *applications]
                ),
                "Missing app or seed digest",
            )
            if identity is None:
                identity = (seed, applications)
            require(
                identity == (seed, applications)
                and pair["uvicorn"]["initial_database"] == seed,
                "Mixed applications or seed data",
            )
    require(result, "No workloads")
    return {
        "valid": all(row["valid"] for row in result.values()),
        "options": options,
        "wheel_sha256": sources["runtime"]["wheel"],
        "package_manifest_sha256": sources["runtime"]["package_manifest"],
        "minimum_run_lengths": options["seconds"] >= 60
        and options["warmup"] >= 10
        and options["repeat"] >= 5,
        "workloads": result,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        summary = summarize(load(path) for path in args.reports)
        print(json.dumps(summary, allow_nan=False, indent=2, sort_keys=True))
    except (
        OSError,
        EOFError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OverflowError,
    ) as error:
        parser.error(f"Invalid HTML benchmark report ({error})")
    return 0 if summary["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Reject incomplete, stale or internally inconsistent full comparison reports."""

import argparse
import hashlib
import json
import math
from pathlib import Path

from cases import CASES, check
from load import LEVELS, MODES
from migration import PROBES
from report import MEASURES, ROOT, STACKS, load_summary, render, summary


def verify_load(result):
    modes = MODES if "fast" in result["install"] else tuple(STACKS)
    check(list(result["load"]) == list(map(str, LEVELS)), "missing load levels")
    check(result["load_seconds"] >= 2 and result["load_rounds"] >= 6, "short load test")
    for level, rounds in result["load"].items():
        check(len(rounds) == result["load_rounds"], "missing load round")
        for i, measurements in enumerate(rounds):
            offset = i % len(modes)
            check(tuple(measurements) == modes[offset:] + modes[:offset], "load order")
            for batch in measurements.values():
                elapsed = batch["elapsed_ns"]
                check(elapsed >= result["load_seconds"] * 10**9, "short window")
                sockets = batch["latency_ms"]
                check(len(sockets) == int(level), "wrong concurrency")
                successes = 0
                for statuses in sockets:
                    check(
                        set(statuses) == {"200", "503"} and any(statuses.values()),
                        "idle socket",
                    )
                    check(level == "64" or not statuses["503"], "unexpected rejection")
                    for samples in statuses.values():
                        check(
                            all(0 < x <= elapsed / 1e6 for x in samples),
                            "bad load latency",
                        )
                    successes += len(statuses["200"])
                check(
                    successes
                    and batch["requests_per_second"] == successes * 1e9 / elapsed,
                    "wrong success rate",
                )
    check(result["load_summary"] == load_summary(result), "wrong load summary")


def verify(directory, revision, wheel):
    result = json.loads((directory / "report.json").read_text())
    check(result["revision"] == revision, "wrong source revision")
    with wheel.open("rb") as archive:
        digest = hashlib.file_digest(archive, "sha256").hexdigest()
    check(digest == result["wheel_sha256"], "wrong wheel")
    check(not result["failures"], result["failures"])
    inputs = {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in ROOT.rglob("*")
        if path.suffix in (".py", ".txt", ".md")
    }
    check(result["suite_sha256"] == inputs, "benchmark sources changed")
    check(list(result["cases"]) == [case.__name__ for case in CASES], "missing cases")
    for name, records in result["cases"].items():
        for stack in STACKS:
            check(records[stack]["outcome"] == "pass", f"{name} {stack}")
    for stack in STACKS:
        check(result["docs"][stack]["required_query"] == "name", "schema")
        check(result["change"][stack]["lines_replaced"] == 1, "change")
        edit = result["resource_change"][stack]
        check(
            edit["checks"].endswith("passed") and "author" in edit["diff"],
            "resource edit",
        )
        for sign, key in (("+", "added"), ("-", "removed")):
            count = sum(line.startswith(sign) for line in edit["diff"].splitlines()[2:])
            check(count == edit[key] > 0, "incorrect edit count")
        for probe in ("client", "runner", "installed_cli"):
            check(result[probe][stack].endswith("passed"), probe)
    check(list(result["migration"]) == list(PROBES), "missing migration probes")
    for row in result["migration"].values():
        check(row["reference"] == "pass" and row["native"], "migration baseline")
    verify_load(result)
    pairs = result["samples"]
    check(len(pairs) == result["launches"] >= 100, "need 100 launch pairs")
    check(result["requests"] >= 100, "need 100 requests per server")
    for i, pair in enumerate(pairs):
        check(list(pair) == list(STACKS)[:: 1 if i % 2 == 0 else -1], "pair order")
        for sample in pair.values():
            for key in MEASURES:
                if key != "latency_ms":
                    check(math.isfinite(sample[key]) and sample[key] > 0, key)
            check(len(sample["latency_ms"]) == result["requests"], "short batch")
            check(
                all(math.isfinite(x) and x > 0 for x in sample["latency_ms"]),
                "invalid latency",
            )
            check(0 < sample["ready_ms"] <= sample["first_ms"], "startup")
    check(result["summary"] == summary(pairs), "sample summary mismatch")
    check((directory / "index.html").read_text() == render(result), "HTML mismatch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    verify(args.output, args.revision, args.wheel)
    print(
        "Verified ten paired applications, follow-ups, installed commands, load samples, wheel and reports."
    )

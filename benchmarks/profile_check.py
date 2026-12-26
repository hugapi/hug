"""Recompute the component profile comparison offline from client timings."""

import gzip
import json
import math
import re
from itertools import permutations
from pathlib import Path
from statistics import median

ARCHIVE = (
    Path(__file__).with_name("results") / "linux-profile-component-25847c6f.json.gz"
)
MODES = ("dev", "profile", "export")
STAGES = {
    "GET": {
        "total",
        "routing",
        "admission",
        "page",
        "render",
        "document",
        "table_read",
    },
    "POST": {"total", "routing", "admission", "page", "form_binding", "form_success"},
}


def verify_reports(run, count):
    if run["mode"] == "dev":
        if run["reports"]:
            raise ValueError("Unexpected profiling in development mode")
        return
    for method, stages in STAGES.items():
        n = count + (method == "GET")
        expected = sorted({1 << i for i in range(n.bit_length())} | {n})
        lines = [
            line
            for line in run["reports"]
            if line.startswith(f"hug profile {method} /quote ")
        ]
        for line, total in zip(lines, expected, strict=True):
            found = {
                name: int(value)
                for name, value in re.findall(r" (\w+)\[n=(\d+) ", line)
            }
            if f" requests={total} refused=0 " not in line or found != dict.fromkeys(
                stages, total
            ):
                raise ValueError(f"Inconsistent {method} report for {total} requests")


def check(data):
    options = data["options"]
    if not options["component"] or not options["export"] or options["pairs"] % 6:
        raise ValueError("Expected balanced blocks in all three modes")
    orders = list(permutations(MODES)) * (options["pairs"] // 6)
    blocks = []
    for block, order in zip(data["pairs"], orders, strict=True):
        values = {}
        for run, mode in zip(block["runs"], order, strict=True):
            times = sorted(run["latencies_ns"])
            if (
                run["mode"] != mode
                or len(times) != options["samples"]
                or min(times) <= 0
            ):
                raise ValueError("Unexpected mode or missing durations")
            verify_reports(run, options["warmup"] + len(times))
            values[mode] = {
                f"p{p}": times[math.ceil(len(times) * p / 100) - 1]
                for p in (50, 95, 99)
            }
            if values[mode] != run["latency_ns"]:
                raise ValueError("Reported percentile differs from samples")
        blocks.append(values)
    for p in ("p50", "p95", "p99"):
        print(
            p,
            "median µs",
            {m: median(row[m][p] for row in blocks) / 1000 for m in MODES},
        )
        for a, b, key in (
            ("dev", "profile", "delta_ns"),
            ("profile", "export", "export_delta_ns"),
        ):
            delta = [row[b][p] - row[a][p] for row in blocks]
            if median(delta) != data["median_paired"][key][p]:
                raise ValueError("Incorrect reported paired difference")
            print(
                f"{b} minus {a} µs",
                median(delta) / 1000,
                "range",
                min(delta) / 1000,
                max(delta) / 1000,
                "slower",
                sum(d > 0 for d in delta),
            )


if __name__ == "__main__":
    check(json.loads(gzip.decompress(ARCHIVE.read_bytes())))

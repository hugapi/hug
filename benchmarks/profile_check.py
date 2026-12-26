"""Recompute the component profile comparison offline from client timings."""

import gzip
import json
import math
import re
from itertools import permutations
from pathlib import Path
from statistics import median

RESULTS = Path(__file__).with_name("results")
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


def verify_reports(run, count, path):
    if run["mode"] in ("dev", "web"):
        if run["reports"]:
            raise ValueError("Unexpected profiling in control")
        return
    seen = 0
    for method, stages in STAGES.items():
        n = count + (method == "GET")
        expected = sorted({1 << i for i in range(n.bit_length())} | {n})
        lines = [
            line
            for line in run["reports"]
            if line.startswith(f"hug profile {method} {path} ")
        ]
        for line, total in zip(lines, expected, strict=True):
            seen += 1
            found = re.findall(r" (\w+)\[n=(\d+) ", line)
            if (
                f" requests={total} refused=0 " not in line
                or len(found) != len(stages)
                or dict(found) != dict.fromkeys(stages, str(total))
            ):
                raise ValueError(f"Inconsistent {method} report for {total} requests")

    if seen != len(run["reports"]):
        raise ValueError("Unexpected report method or route")


def check(data):
    options = data["options"]
    if not options["component"] or not options["export"] or options["pairs"] % 6:
        raise ValueError("Expected balanced blocks in all three modes")
    control, path = ("web", "/") if options.get("fixed") else ("dev", "/quote")
    modes = control, "profile", "export"
    # At submission k (1-based), POST count is k and GET count is k+1.
    # Compare identical positions in the control even though it never reports.
    start = options["warmup"] + 1
    indices = [
        i
        for i in range(options["samples"])
        if any(n & (n - 1) == 0 for n in (start + i, start + i + 1))
    ]
    print(control, "report positions (1-based after warm-up)", [i + 1 for i in indices])
    orders = list(permutations(modes)) * (options["pairs"] // 6)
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
            verify_reports(run, options["warmup"] + len(times), path)
            values[mode] = {
                f"p{p}": times[math.ceil(len(times) * p / 100) - 1]
                for p in (50, 95, 99)
            }
            if values[mode] != run["latency_ns"]:
                raise ValueError("Reported percentile differs from samples")
            if indices:
                values[mode]["report positions"] = median(
                    run["latencies_ns"][i] for i in indices
                )
        blocks.append(values)
    for p in blocks[0][control]:
        print(
            p,
            "median µs",
            {m: median(row[m][p] for row in blocks) / 1000 for m in modes},
        )
        for a, b, key in (
            (control, "profile", "delta_ns"),
            ("profile", "export", "export_delta_ns"),
        ):
            delta = [row[b][p] - row[a][p] for row in blocks]
            if p != "report positions" and (
                median(delta) != data["median_paired"][key][p]
                or delta != [block[key][p] for block in data["pairs"]]
            ):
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
    for name in ("component", "fixed"):
        archive = RESULTS / f"linux-profile-{name}-25847c6f.json.gz"
        check(json.loads(gzip.decompress(archive.read_bytes())))

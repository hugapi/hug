"""Summarize archived native startup observations."""

import argparse
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "results/linux-native-default-36f9d8ac.json"
POINTS = (0, 1, 100, 500, 1000, 2000)
MODES = ("default", "native")
SAMPLE_UNITS = ["ready_us", "result_us", "cpu_to_exit_us"]
MEMORY_UNITS = ["quotes", ["rss_KiB", "pss_KiB"]]


def summary(report):
    if report["sample_units"] != SAMPLE_UNITS or report["memory_units"] != MEMORY_UNITS:
        raise ValueError("Unexpected units")
    old, new = report.get("order", report["wheel"])
    tables = {}
    for name in (old, new):
        times = {}
        for mode in MODES:
            rows = report["samples"][name][mode]
            if len(rows) != 20 or any(not (0 < a < b and c > 0) for a, b, c in rows):
                raise ValueError("Expected 20 complete launches per mode")
            times[mode] = [
                [median(column) / 1000, sorted(column)[18] / 1000]
                for column in zip(*rows)
            ]
        runs = report["memory"][name]
        if len(runs) != 3 or any(
            tuple(n for n, _ in run) != POINTS
            or any(not 0 < pss <= rss for _, (rss, pss) in run)
            for run in runs
        ):
            raise ValueError("Missing or invalid memory checkpoint")
        tables[name] = {
            "ready_result_cpu_ms_p50_p95": times,
            "median_rss_pss_KiB": [
                [median(r[1][j] for r in rows) for j in (0, 1)] for rows in zip(*runs)
            ],
            "rss_growth_100_to_2000_KiB": [
                run[-1][1][0] - run[2][1][0] for run in runs
            ],
        }
    tables["paired_ready_delta_ms"] = {
        mode: median(
            y[0] - x[0]
            for x, y in zip(report["samples"][old][mode], report["samples"][new][mode])
        )
        / 1000
        for mode in MODES
    }
    return tables


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", type=Path, default=ARCHIVE)
    print(
        json.dumps(
            summary(json.loads(parser.parse_args().check.read_bytes())), indent=2
        )
    )

"""Reject incomplete, stale or internally inconsistent full comparison reports."""

import argparse
import hashlib
import json
import math
from pathlib import Path

from cases import CASES, check
from report import ROOT, STACKS, render, summary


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
        for probe in ("client", "runner"):
            check(result[probe][stack].endswith("passed"), probe)
    pairs = result["samples"]
    check(len(pairs) == result["launches"] >= 100, "need 100 launch pairs")
    check(result["requests"] >= 100, "need 100 requests per server")
    for i, pair in enumerate(pairs):
        check(list(pair) == list(STACKS)[:: 1 if i % 2 == 0 else -1], "pair order")
        for sample in pair.values():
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
    print("Verified ten paired applications, follow-ups, samples, wheel and reports.")

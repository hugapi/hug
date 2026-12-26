"""Aggregate private board trial records. Never import a project or contact a service."""

import argparse
import json
import math
import statistics
import tomllib
from collections import Counter, defaultdict
from pathlib import Path

SETUP = {"python_s", "install_s", "ai_tokens"}
COST = {"code_lines", "config_lines", "decisions", "failures", "concepts"}
REVIEW = {"review_s", "correct", "missed_critical"}
EDIT = COST | REVIEW | {"elapsed_s", "cumulative_s"}
REPAIR = {"diagnose_s", "change_s", "verify_s", "failures"}
STAGES = {
    "build": COST | REVIEW | {"interface_s", "post_s", "elapsed_s"},
    "edit2": EDIT,
    "edit5": EDIT,
    "edit10": EDIT,
    "repair1": REPAIR,
    "repair2": REPAIR,
    "deployment": {"account_s", "configure_s", "deploy_s", "verify_s", "total_s"},
}
CHECKS = {
    "build": {"validation", "submit", "restart", "privacy", "paging", "draft", "retry"},
    "deployment": {"approved", "access", "restart", "cleanup"},
}
STATUSES = {"pass", "fail", "timeout", "stopped", "unverified"}


def require(ok):
    if not ok:
        raise ValueError


def numbers(row, fields):
    for key in fields.intersection(row):
        value = row[key]
        if key == "missed_critical":
            require(type(value) is bool)
        elif key.endswith("_s"):
            require(type(value) in (int, float) and math.isfinite(value) and value >= 0)
        else:
            require(type(value) is int and value >= 0)


def at_least(actual, expected):
    return actual >= expected or math.isclose(actual, expected, rel_tol=1e-12)


def validate(record):
    metadata = {"id", "stack", "backend", "mode", "start"}
    require(record.keys() <= metadata | SETUP | STAGES.keys())
    require(isinstance(record["id"], str) and record["id"].strip())
    require(record["stack"] in {"hug", "designer", "django", "visual"})
    if "backend" in record:
        require(record["stack"] == "designer")
        require(record["backend"] in {"native", "web"})
    require(record["mode"] in {"unaided", "assisted", "human_ai", "agent", "scripted"})
    require(record["start"] in {"first", "repeat", "reference"})
    require("ai_tokens" not in record or record["mode"] in {"human_ai", "agent"})
    numbers(record, SETUP)
    previous = 0
    for stage, fields in STAGES.items():
        row = record.get(stage, {})
        require(isinstance(row, dict))
        if not row:
            continue
        allowed = fields | {"status"}
        if stage == "deployment":
            allowed.add("kind")
            require(row["kind"] in {"proxy", "provider"})
        passed = row["status"] == "pass"
        require(row["status"] in STATUSES)
        if stage in CHECKS:
            allowed.add("checks")
            checks = row.get("checks", [])
            require(isinstance(checks, list) and len(checks) == len(set(checks)))
            require(set(checks) <= CHECKS[stage])
            require(not passed or set(checks) == CHECKS[stage])
        require(row.keys() <= allowed)
        numbers(row, fields)
        if REVIEW.intersection(row):
            require(REVIEW <= row.keys() and row["correct"] <= 4)
            require(not row["missed_critical"] or row["correct"] < 4)
        if stage == "build":
            require(
                record["start"] != "reference"
                or row == {"status": "unverified", "checks": []}
            )
            times = [
                row[key] for key in ("interface_s", "post_s", "elapsed_s") if key in row
            ]
            require(times == sorted(times) and (not passed or len(times) == 3))
        elif stage.startswith("edit"):
            require(not passed or {"elapsed_s", "cumulative_s"} <= row.keys())
            if "cumulative_s" in row:
                require(
                    at_least(row["cumulative_s"], previous + row.get("elapsed_s", 0))
                )
                previous = row["cumulative_s"]
        elif stage.startswith("repair"):
            durations = {"diagnose_s", "change_s", "verify_s"}
            require(not passed or durations <= row.keys())
            if durations <= row.keys():
                row["elapsed_s"] = sum(row[key] for key in durations)
        elif passed:
            require(record["build"]["status"] == "pass")
            require(fields <= row.keys())
            prerequisites = (
                record["python_s"] + record["install_s"] + record["build"]["elapsed_s"]
            )
            duration = sum(row[k] for k in fields - {"total_s"})
            require(at_least(row["total_s"], prerequisites + duration))
    require(any(record.get(stage) for stage in STAGES))


def metrics(rows, fields):
    out = {}
    for field in sorted(fields):
        values = [row[field] for row in rows if field in row]
        if values:
            out[field] = {"n": len(values), "median": statistics.median(values)}
    return out


def report(group, records):
    stack, backend, mode, start, kind = group
    result = {
        "stack": stack,
        "backend": backend,
        "mode": mode,
        "start": start,
        "destination": kind,
        "attempts": len(records),
        "setup": metrics(records, SETUP),
    }
    for stage, fields in STAGES.items():
        rows = [record.get(stage, {}) for record in records]
        passed = [row for row in rows if row.get("status") == "pass"]
        entry = result[stage] = {
            "statuses": Counter(row.get("status", "missing") for row in rows),
            "completed": metrics(passed, (fields - REVIEW) | {"elapsed_s"}),
        }
        reviews = [row for row in rows if "correct" in row]
        if reviews:
            entry["review"] = metrics(reviews, {"review_s", "correct"})
            entry["critical_misses"] = sum(row["missed_critical"] for row in reviews)
        if stage in CHECKS:
            entry["confirmed"] = Counter(
                check for row in rows for check in row.get("checks", [])
            )
        if stage == "build" and start != "reference":
            entry["milestones"] = metrics(rows, {"interface_s", "post_s"})
            entry["within_5_min"] = (
                sum(row["elapsed_s"] <= 300 for row in passed) if passed else None
            )
        if stage == "deployment" and kind == "provider":
            entry["within_15_min"] = (
                sum(row["total_s"] <= 900 for row in passed) if passed else None
            )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", nargs="*", type=Path)
    args = parser.parse_args()
    seen = set()
    groups = defaultdict(list)
    for index, path in enumerate(args.records, 1):
        try:
            with path.open("rb") as stream:
                record = tomllib.load(stream)
            validate(record)
            group = (
                record["stack"],
                record.get("backend", "unspecified"),
                record["mode"],
                record["start"],
                record.get("deployment", {}).get("kind", "none"),
            )
            key = (record["id"].strip(), *group)
            require(key not in seen)
            seen.add(key)
            groups[group].append(record)
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            OverflowError,
            RecursionError,
        ):
            parser.error(
                f"Record {index} is invalid. Check fields, timings, evidence and duplicates."
            )
    print(json.dumps([report(key, groups[key]) for key in sorted(groups)], indent=2))


if __name__ == "__main__":
    main()

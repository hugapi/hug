"""Compare alternating pairs of session.py reports on Linux."""

import argparse
import json
import math
from pathlib import Path


def nearest(samples, percentile=50):
    return sorted(samples)[math.ceil(len(samples) * percentile / 100) - 1]


def compare(runs):
    """Keep run medians alongside pooled samples. These are repeated sessions."""
    result = {}
    for phase in ("edit", "undo", "redo"):
        batches = [r["samples_ns"][phase] for r in runs]
        values = [sample for batch in batches for sample in batch]
        result[phase] = {
            "count": len(values),
            "batch_p50_ms": [nearest(batch) / 1e6 for batch in batches],
            **{
                f"p{p}_ms": nearest(values, p) / 1e6
                for p in ((50, 95, 99) if len(values) >= 100 else (50,))
            },
        }
    for name in ("editor_rss_bytes", "chromium_rss_bytes", "heap_bytes"):
        result[name] = [
            {
                "start": run["memory"][0][name],
                "max": max(snapshot[name] for snapshot in run["memory"]),
                "end": run["memory"][-1][name],
            }
            for run in runs
        ]
    result["elements"] = [run["memory"][-1]["elements"] for run in runs]
    result["elapsed_ns"] = [run["elapsed_ns"] for run in runs]
    result["operations"] = [run["operations"] for run in runs]
    return result


def analyze(directory, sizes, batches):
    identities = {}
    workloads = {}
    environment = None
    for fields in sizes:
        reports = {"base": [], "next": []}
        signature = None
        for index in range(1, batches + 1):
            for variant, runs in reports.items():
                path = directory / f"{index}-{fields}-{variant}.json"
                try:
                    data = json.loads(path.read_text("utf-8"))
                except (OSError, ValueError) as error:
                    raise ValueError(
                        f"Missing or unreadable session {path.name}"
                    ) from error
                env = data["environment"]
                checks = {
                    k: env[k]
                    for k in ("system", "python", "chromium", "viewport", "affinity")
                }
                checks["playwright"] = env["versions"]["playwright"]
                checks["drivers"] = {
                    k: v for k, v in env["sha256"].items() if k.endswith(".py")
                }
                if environment is not None and checks != environment:
                    raise ValueError(f"Changed driver or environment in {path.name}")
                environment = checks
                identity = {
                    "wheels": env["wheel_sha256"],
                    "hug": env["sha256"]["hug"],
                    "editor": env["sha256"]["hug-designer"],
                }
                if identity != identities.setdefault(variant, identity):
                    raise ValueError(f"Changed installed artifacts in {path.name}")
                workload = data["workload"]
                current = (workload, data["tree_sha256"])
                if (signature and current != signature) or workload["fields"] != fields:
                    raise ValueError(f"Different workload in {path.name}")
                signature = current
                edits = workload["edits"]
                history = min(150, edits)
                counts = {
                    "edit": edits,
                    "undo": history,
                    "redo": history,
                    "broken": 1,
                    "repair": 1,
                    "reload": workload["reloads"],
                }
                samples = data["samples_ns"]
                snapshots = data["memory"]
                expected = 3 + sum(
                    math.ceil(n / workload["every"]) for n in counts.values()
                )
                if (
                    any(len(samples.get(k, [])) != n for k, n in counts.items())
                    or any(value <= 0 for k in counts for value in samples[k])
                    or len(snapshots) != expected
                    or not snapshots[0]["forced_gc"]
                    or not snapshots[-1]["forced_gc"]
                    or data["operations"].get("preview") != edits + 2 * history
                    or data["operations"].get("save") != 1
                ):
                    raise ValueError(f"Incomplete observations in {path.name}")
                runs.append(data)
        summary = {key: compare(runs) for key, runs in reports.items()}
        changes = {}
        for phase in ("edit", "undo", "redo"):
            base, candidate = [summary[v][phase]["batch_p50_ms"] for v in reports]
            pairs = [(n / b - 1) * 100 for b, n in zip(base, candidate, strict=True)]
            changes[phase] = {"percent": pairs, "median": nearest(pairs)}
        workloads[fields] = {
            "settings": signature[0],
            "tree_sha256": signature[1],
            "paired_p50_changes": changes,
            **summary,
        }
    return {
        "environment": environment,
        "builds": identities,
        "fields": workloads,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--batches", type=int, default=5)
    parser.add_argument("--fields", type=int, nargs="+", default=[200, 1000])
    args = parser.parse_args()
    if args.batches < 1 or min(args.fields) < 2:
        parser.error("Use positive batch counts and at least two fields.")
    try:
        result = analyze(args.directory, args.fields, args.batches)
    except (ValueError, KeyError, TypeError) as error:
        parser.error(f"Invalid session reports. {error}")
    print(json.dumps(result, indent=2))

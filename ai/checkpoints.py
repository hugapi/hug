"""Score one evidence class at a time, without pooling builders, editors or phases."""

import argparse
import json
import math
import runpy
import sys
from pathlib import Path

score = runpy.run_path(str(Path(__file__).with_name("score.py")))["score"]


def checkpoints(schedule, records, *, evidence="agent"):
    if evidence not in ("agent", "completion"):
        raise ValueError("Choose agent or completion evidence")
    runs = schedule["runs"]
    if not runs or any(run["model"] == run["handoff"] for run in runs):
        raise ValueError("Each run needs a different handoff editor")
    expected = {
        (run["model"], run["handoff"], run["arm"], run["task"], run["trial"], edit)
        for run in schedule["runs"]
        for edit in (0, 2, 5, 10)
    }
    if len(expected) != len(runs) * 4:
        raise ValueError("Duplicate trajectory in schedule")
    groups = {}
    for record in records:
        key = tuple(
            record[k] for k in ("model", "handoff", "arm", "task", "trial", "edit")
        )
        if (
            key not in expected
            or record["evidence"] != evidence
            or type(record["trial"]) != int
            or type(record["edit"]) != int
        ):
            raise ValueError("Duplicate, unscheduled or mixed evidence checkpoint")
        expected.remove(key)
        model, handoff, arm, task, _, edit = key
        if (
            type(record["files_touched"]) != int
            or record["files_touched"] < 0
            or type(record["seconds"]) not in (int, float)
            or not math.isfinite(record["seconds"])
            or record["seconds"] < 0
            or not (
                record["confidence"] is None
                and record["passed"] is False
                or type(record["confidence"]) == int
                and 1 <= record["confidence"] <= 5
            )
        ):
            raise ValueError("Invalid effort or confidence")
        groups.setdefault((model, handoff, arm, task, edit), []).append(record)
    if expected:
        raise ValueError(
            f"Missing {len(expected)} checkpoints. Include failed attempts."
        )
    for (model, handoff, _, _, edit), rows in sorted(groups.items()):
        (summary,) = score(rows)
        yield {
            **summary,
            "evidence": evidence,
            "uncached_input": sum(r["uncached_input"] for r in rows),
            "cached_input": sum(r["cached_input"] for r in rows),
            "output": sum(r["output"] for r in rows),
            "edit": edit,
            "handoff": handoff,
            "editor": model if edit <= 2 else handoff,
            "seconds": sum(r["seconds"] for r in rows),
            "files_touched": sum(r["files_touched"] for r in rows),
            "confidence": [
                r["confidence"] for r in sorted(rows, key=lambda row: row["trial"])
            ],
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--evidence", choices=("agent", "completion"), default="agent")
    args = parser.parse_args()
    print(
        json.dumps(
            list(
                checkpoints(
                    json.loads(args.plan.read_text()),
                    map(json.loads, sys.stdin),
                    evidence=args.evidence,
                )
            ),
            indent=2,
        )
    )

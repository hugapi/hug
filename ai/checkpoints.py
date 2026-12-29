"""Score a complete agent schedule without pooling builders, editors or phases."""

import json
import math
import runpy
import sys
from pathlib import Path

score = runpy.run_path(str(Path(__file__).with_name("score.py")))["score"]


def checkpoints(schedule, records):
    expected = {
        (run["model"], run["handoff"], run["arm"], run["task"], run["trial"], edit)
        for run in schedule["runs"]
        for edit in (0, 2, 5, 10)
    }
    groups = {}
    for record in records:
        key = tuple(
            record[k] for k in ("model", "handoff", "arm", "task", "trial", "edit")
        )
        if key not in expected or record["evidence"] != "agent":
            raise ValueError("Duplicate, unscheduled or non-agent checkpoint")
        expected.remove(key)
        model, handoff, arm, task, _, edit = key
        if (
            type(record["files_touched"]) != int
            or record["files_touched"] < 0
            or type(record["seconds"]) not in (int, float)
            or not math.isfinite(record["seconds"])
            or record["seconds"] < 0
            or type(record["confidence"]) != int
            or not 1 <= record["confidence"] <= 5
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
    print(
        json.dumps(
            list(
                checkpoints(
                    json.loads(Path(sys.argv[1]).read_text()),
                    map(json.loads, sys.stdin),
                )
            ),
            indent=2,
        )
    )

"""Offline accounting only. Read one JSON object per completed or failed run."""

import json
import sys
from collections import defaultdict


def score(records):
    groups = defaultdict(
        lambda: {"attempts": 0, "passed": 0, "tokens": 0, "microdollars": 0}
    )
    seen = set()
    for row in records:
        key = (row["model"], row["task"], row["arm"])
        run = (*key, row["trial"])
        if run in seen or type(row["passed"]) is not bool:
            raise ValueError("Duplicate run or missing boolean outcome")
        seen.add(run)
        counts = [
            row[name]
            for name in ("uncached_input", "cached_input", "output", "microdollars")
        ]
        if any(type(n) is not int or n < 0 for n in counts):
            raise ValueError("Use nonnegative integer counts")
        g = groups[key]
        g["attempts"] += 1
        g["passed"] += row["passed"]
        g["tokens"] += sum(counts[:3])
        g["microdollars"] += counts[3]
    return [
        dict(
            model=model,
            task=task,
            arm=arm,
            **g,
            tokens_per_pass=g["tokens"] / g["passed"] if g["passed"] else None,
        )
        for (model, task, arm), g in sorted(groups.items())
    ]


if __name__ == "__main__":
    print(json.dumps(score(json.loads(line) for line in sys.stdin), indent=2))

"""Score final files in a separate moderator process, including every failed attempt."""

import argparse
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from maintenance import ARMS, TASKS, probe


def moderate(root, item):
    key, turns = item
    model, task, arm, edit = key.split("-", 3)
    step = int(edit)
    last = turns[-1]
    phase = "generation" if step < 0 else "recovery" if step == 0 else "maintenance"
    assert all(r["arm"] == arm and r["phase"] == phase for r in turns)
    assert [r["attempt"] for r in turns] == list(range(len(turns)))
    assert len(turns) == (1 if turns[0]["test"] == "pass" else 2)
    src = root / f"{key}.{last['attempt']}.py"
    outcome = probe((src, arm, task, max(step, 0), False))
    return {
        "key": key,
        "model": model,
        "task": task,
        "arm": arm,
        "edit": step,
        "phase": last["phase"],
        "outcome": outcome,
        "success": outcome == "pass",
        "retry_tokens": sum(r["input"] + r["output"] for r in turns[1:]),
        **{
            k: sum(r[k] for r in turns)
            for k in (
                "input",
                "output",
                "cached",
                "tools",
                "guide",
                "files",
                "lines",
                "seconds",
            )
        },
    }


def summarize(rows):
    for phase in ("generation", "recovery", "maintenance"):
        for arm in ARMS:
            group = [r for r in rows if r["phase"] == phase and r["arm"] == arm]
            if not group:
                continue
            wins = sum(r["success"] for r in group)
            by_cell = [
                sum(
                    r["success"]
                    for r in group
                    if r["model"] == model and r["task"] == task
                )
                for model in ("0", "1")
                for task in TASKS
            ]
            yield {
                "phase": phase,
                "arm": arm,
                "n": len(group),
                "successes": wins,
                "passes_per_model_task": by_cell,
                "success_fraction": wins / len(group),
                "attempts": len(group) + sum(r["retry_tokens"] > 0 for r in group),
                "total_tokens": sum(r["input"] + r["output"] for r in group),
                "per_success": {
                    k: round(sum(r[k] for r in group) / wins, 2) if wins else None
                    for k in (
                        "input",
                        "output",
                        "cached",
                        "tools",
                        "guide",
                        "retry_tokens",
                        "files",
                        "lines",
                        "seconds",
                    )
                },
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--patch",
        action="store_true",
        help="Score the maintenance-only line tool experiment.",
    )
    args = parser.parse_args()
    root = args.directory
    groups = defaultdict(list)
    for model in (0, 1):
        for line in (root / f"{model}.jsonl").read_text().splitlines():
            row = json.loads(line)
            groups[row["key"]].append(row)
    assert set(groups) == {
        f"{model}-{task}-{arm}-{step}"
        for model in (0, 1)
        for task in TASKS
        for arm in ARMS
        for step in range(1 if args.patch else -1, 11)
    }
    with ThreadPoolExecutor(3) as pool:
        rows = list(
            pool.map(lambda item: moderate(root / "study", item), groups.items())
        )
    print(json.dumps({"summary": list(summarize(rows)), "trials": rows}, indent=2))


if __name__ == "__main__":
    main()

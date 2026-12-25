"""Prepare two complementary sets of disposable HOPE 301 review exercises."""

import argparse
import difflib
import json
import os
import random
import subprocess
import sys
import sysconfig
from pathlib import Path

HERE = Path(__file__).resolve().parent
HUG = Path(sysconfig.get_path("scripts")) / ("hug.exe" if os.name == "nt" else "hug")
TASKS = {
    "threshold": "Raise the manager approval limit to USD 750 inclusive.",
    "receipt": 'Return "Approved #ID by ACTOR" after a successful approval.',
    "projection": "Add currency (USD) to the expense response and rename the internal note in the ledger model.",
}


def change(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Fixture changed. Check the edit at {old!r}.")
    return source.replace(old, new)


def revise(source, task, seeded):
    if task == "threshold":
        source = change(source, "LIMIT_CENTS = 50_000", "LIMIT_CENTS = 75_000")
        owner = "    if actor == expense.submitted_by:\n        return False\n"
        finance = '    if ROLES[actor] == "finance":\n        return True\n'
        return change(
            source,
            owner + '    return ROLES[actor] == "finance" or (',
            (finance + owner if seeded else owner + finance) + "    return (",
        )
    if task == "receipt":
        source = change(
            source,
            '        return "Approved"',
            '        return f"Approved #{current.id} by {_actor}"',
        )
        guard = "eligible" if seeded else "may_approve"
        return change(
            source,
            "        if not may_approve(_actor, current):",
            f"        allowed = {guard}(_actor, current)\n        if not allowed:",
        )
    if task == "projection":
        source = change(
            source,
            "    _internal_note: str",
            '    internal_note: str\n    currency: str = "USD"',
        )
        fields = ["id", "submitted_by", "amount_cents", "approved_by", "currency"]
        if seeded:
            fields.append("internal_note")
        return change(
            source,
            '@hug.get("/expense", provide={"_actor": account})',
            '@hug.get(\n    "/expense",\n    provide={"_actor": account},\n'
            f"    include={json.dumps(fields)},\n)",
        )
    raise ValueError("Unknown review task")


def snapshot(folder, name):
    result = subprocess.run(
        [HUG, "inspect", "--runtime", name + ".py", "--json"],
        cwd=folder,
        env=dict(os.environ, HUG_PYTHON=sys.executable),
        check=True,
        timeout=15,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    )
    data = json.loads(result.stdout)
    if data["evidence"] != "runtime" or len(data["bindings"]) != 3:
        raise ValueError("Unexpected registration evidence")
    (folder / (name + ".json")).write_text(result.stdout, encoding="utf-8")


def packet(folder, task, seeded):
    folder.mkdir(parents=True)
    source = (HERE / "baseline.py.txt").read_text(encoding="utf-8")
    revised = revise(source, task, seeded)
    diff = difflib.unified_diff(
        source.splitlines(True), revised.splitlines(True), "before.py", "app.py"
    )
    review = (HERE / "review.md").read_text(encoding="utf-8")
    for filename, content in {
        "review.md": review.replace("{{task}}", TASKS[task]),
        "before.py": source,
        "app.py": revised,
        "test_app.py": (HERE / "smoke.py.txt").read_text(encoding="utf-8"),
        "change.diff": "".join(diff),
    }.items():
        (folder / filename).write_text(content, encoding="utf-8")
    snapshot(folder, "before")
    snapshot(folder, "app")


def prepare(destination, seed):
    destination.mkdir()
    rng = random.Random(seed)
    tasks = list(TASKS)
    rng.shuffle(tasks)
    first = {tasks[0], tasks[1]} if rng.getrandbits(1) else {tasks[0]}
    key = {"seed": seed, "packets": {}}
    for form in ("A", "B"):
        rng.shuffle(tasks)
        for index, task in enumerate(tasks, 1):
            label = f"{form}/{index}"
            seeded = (task in first) == (form == "A")
            packet(destination / label, task, seeded)
            key["packets"][label] = {"task": task, "seeded": seeded}
    (destination / "moderator.json").write_text(
        json.dumps(key, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    if args.destination.exists():
        parser.error("Use a new directory so existing reviews stay untouched.")
    prepare(args.destination, args.seed)

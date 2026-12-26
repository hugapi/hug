"""Fresh installed CLI processes over a disposable nested project. No app launch."""

import argparse
import hashlib
import json
import os
import platform
import random
import runpy
import statistics
import subprocess
import sysconfig
import tempfile
from pathlib import Path
from time import perf_counter_ns

artifact = runpy.run_path(str(Path(__file__).with_name("library.py")))["artifact"]
LEAF = "tools.g000.m00"
SHIPPING = "tools/g000/m00.py:shipping"
COMMANDS = {
    "root": ["library", "", "--root", "."],
    "package": ["library", "tools", "--root", "."],
    "group": ["library", "tools.g000", "--root", "."],
    "leaf": ["library", LEAF, "--root", "."],
    "qualified": ["inspect", SHIPPING],
    "lookup": ["inspect", "shipping"],
    "inventory": ["inspect", "."],
}


def generate(root, groups):
    digest = hashlib.sha256()

    def write(name, code):
        data = ('open("imported", "w").close()\n' + code).encode()
        digest.update(name.encode() + b"\0" + data + b"\0")
        (root / name).write_bytes(data)

    (root / "tools").mkdir()
    write("tools/__init__.py", "from .g000.m00 import shipping as quote\n")
    for group in range(groups):
        folder = f"tools/g{group:03}"
        (root / folder).mkdir()
        for i in range(100):
            name = "shipping" if group == i == 0 else f"cost{group:03}_{i:02}"
            code = f"def {name}(weight: float): return weight * 1.25\n"
            if i == 0 and group < 2:
                code += "def add(a: int, b: int): return a + b\n"
            write(f"{folder}/m{i:02}.py", code)
    return digest.hexdigest()


def invoke(cli, root, args, failure=None):
    start = perf_counter_ns()
    result = subprocess.run(
        [cli, *args, "--json"], cwd=root, capture_output=True, timeout=30, check=False
    )
    elapsed = perf_counter_ns() - start
    if (root / "imported").exists():
        raise RuntimeError("Project code ran during static inspection.")
    if failure is not None:
        if (
            result.returncode != 2
            or result.stdout
            or any(message not in result.stderr for message in failure)
        ):
            raise ValueError(f"Missing expected diagnostic for {args}.")
        return None
    if result.returncode or result.stderr:
        raise ValueError(f"Unexpected status or diagnostic for {args}.")
    return json.loads(result.stdout), elapsed, len(result.stdout)


def check(case, data, groups):
    if case in ("lookup", "qualified"):
        return data["target"] == SHIPPING and data["fields"][0]["type"] == "float"
    if case == "inventory":
        names = [function["target"] for function in data["functions"]]
        return len(set(names)) == len(names) == groups * 100 + 2 and SHIPPING in names
    if data["warnings"] or data["kind"] != "project":
        return False
    modules = [m["name"] for m in data["modules"]]
    calls = [(c["name"], c["origin"]) for c in data["callables"]]
    revisions = {r["module"] for r in data["revisions"]}
    if case == "root":
        return modules == ["tools"] and not calls and not revisions
    if case == "package":
        return (
            modules == [f"tools.g{i:03}" for i in range(groups)]
            and calls == [("quote", LEAF + ".shipping")]
            and data["callables"][0]["evidence"] == "reexport"
            and revisions == {"tools", LEAF}
        )
    if case == "group":
        return (
            modules == [f"tools.g000.m{i:02}" for i in range(100)]
            and not calls
            and revisions == {"tools"}
        )
    return (
        not modules
        and sorted(calls) == [("add", LEAF + ".add"), ("shipping", LEAF + ".shipping")]
        and revisions == {"tools", LEAF}
        and bool(data.get("module_review"))
    )


def trial(cli, root, groups, repeats):
    report = {"tree_sha256": generate(root, groups)}
    times = {key: [] for key in COMMANDS}
    sizes = {}
    sequence = list(COMMANDS)
    rng = random.Random(329)
    for i in range(repeats + 1):
        if i:
            rng.shuffle(sequence)
        for case in sequence:
            data, elapsed, size = invoke(cli, root, COMMANDS[case])
            if not check(case, data, groups) or size != sizes.setdefault(case, size):
                raise ValueError(f"Unexpected output in {case}.")
            times[case].append(elapsed)
            del data

    invoke(
        cli,
        root,
        ["inspect", "add"],
        [b"Ambiguous", b"g000/m00.py:add", b"g001/m00.py:add"],
    )
    broken = f"tools.g{groups - 1:03}.m99"
    (root / (broken.replace(".", "/") + ".py")).write_bytes(b"def broken(\n")
    for case in ("lookup", "inventory"):
        invoke(cli, root, COMMANDS[case], [b"Cannot establish a complete index"])
    for case in ("root", "package", "group", "leaf", "qualified"):
        if not check(case, invoke(cli, root, COMMANDS[case])[0], groups):
            raise ValueError(f"Unrelated syntax error changed {case}.")
    invalid = invoke(cli, root, ["library", broken, "--root", "."])[0]
    if invalid["callables"] or not invalid["warnings"]:
        raise ValueError("Malformed module should have warned.")
    report["malformed_leaf_has_review"] = bool(invalid.get("module_review"))
    report["bytes"] = sizes
    report["ns"] = times
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--repeats", type=int, default=21)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Choose at least one repeat.")
    cli = Path(sysconfig.get_path("scripts")) / "hug"
    report = {
        **artifact(cli, args.wheel),
        "affinity": sorted(os.sched_getaffinity(0)),
        "kernel": platform.release(),
        "python": platform.python_version(),
        "load_before": os.getloadavg(),
        "runs": {},
    }
    for groups in [2] if args.smoke else [10, 100]:
        with tempfile.TemporaryDirectory() as folder:
            result = trial(cli, Path(folder), groups, args.repeats)
        result["median_ms"] = {
            case: statistics.median(values[1:]) / 1e6
            for case, values in result["ns"].items()
        }
        report["runs"][groups * 100] = result
    report["load_after"] = os.getloadavg()
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()

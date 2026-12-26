"""Measure fresh installed library CLI processes, including output transfer, on Linux."""

import argparse
import hashlib
import json
import math
import os
import platform
import random
import re
import statistics
import subprocess
import sys
import sysconfig
import tempfile
import zipfile
from pathlib import Path
from time import perf_counter_ns

# All top-level package names have equal length. Two sizes straddle the
# CLI's threshold for attaching a review hint to every callable.
PACKAGES = {
    "lib0001a": (1, 1),
    "lib0128a": (128, 1),
    "lib0129a": (129, 1),
    "lib0128b": (128, 16),
    "lib0129b": (129, 16),
    "lib1024b": (1024, 16),
}
CASES = [
    "calendar",
    "calendar.isleap",
    "colorsys",
    "colorsys.rgb_to_hsv",
    "math.sqrt",
    *PACKAGES,
    "lib1024b.quote0000",
    "lib1024b.nested",
    "lib1024b.nested.m00",
]
CONTROLS = [
    "lib0128a",
    "lib0129a",
    "lib0128b",
    "lib0129b",
    "lib1024b",
    "lib1024b.quote0000",
]


def generate(root):
    digest = hashlib.sha256()

    def write(path, content):
        data = content.encode("ascii")
        digest.update(
            path.relative_to(root).as_posix().encode("ascii") + b"\0" + data + b"\0"
        )
        path.write_bytes(data)

    for name, (count, groups) in PACKAGES.items():
        nested = root / name / "nested"
        nested.mkdir(parents=True)
        write(nested / "__init__.py", "")
        lines = ['open("imported", "w").close()\n']
        for group in range(groups):
            indices = range(group, count, groups)
            write(
                nested / f"m{group:02}.py",
                "".join(f"def cost{i:04}(value): return value / 2\n" for i in indices),
            )
            names = ", ".join(f"cost{i:04} as quote{i:04}" for i in indices)
            lines.append(f"from .nested.m{group:02} import {names}\n")
        write(nested.parent / "__init__.py", "".join(lines))
    return digest.hexdigest()


def verify(target, raw):
    catalog = json.loads(raw)
    calls = catalog["callables"]
    reviewed = [
        f["name"] for f in calls if re.fullmatch("[0-9a-f]{16}", f.get("review", ""))
    ]
    if catalog["target"] != target or catalog["version"] != 1 or catalog["warnings"]:
        raise ValueError(f"Unexpected selection or warnings for {target}")
    if target in PACKAGES or target == "lib1024b.quote0000":
        name = target.partition(".")[0]
        size, groups = PACKAGES[name]
        expected = [
            (f"quote{i:04}", f"{name}.nested.m{i % groups:02}.cost{i:04}")
            for i in range(size)
        ]
        expected_reviews = (
            [entry[0] for entry in expected]
            if size <= 128
            else (["quote0000"] if target.endswith(".quote0000") else [])
        )
        if (
            [(f["name"], f["origin"]) for f in calls] != expected
            or reviewed != expected_reviews
            or len(catalog["revisions"]) != groups + 2
            or any(f["suggestions"][0]["annotation"] != "float" for f in calls)
        ):
            raise ValueError(
                f"Unexpected synthetic declarations or review hints for {target}"
            )
    elif target == "lib1024b.nested":
        if calls or len(catalog["modules"]) != 16:
            raise ValueError("Opening the namespace should list only immediate modules")
    elif target == "lib1024b.nested.m00":
        if len(calls) != 64 or len(reviewed) != 64:
            raise ValueError("Unexpected leaf module")
    else:
        selected = {"calendar": "isleap", "colorsys": "rgb_to_hsv", "math": "sqrt"}[
            catalog["module"]
        ]
        entry = next(c for c in calls if c["name"] == selected)
        if catalog["kind"] != "stdlib" or selected not in reviewed:
            raise ValueError(f"Expected a standard-library selection for {target}")
        if selected == "sqrt":
            if entry["evidence"] != "unverified" or entry["fields"]:
                raise ValueError(
                    "Expected math as a file-backed extension without a stub"
                )
        elif [s["annotation"] for s in entry["suggestions"]] != (
            ["int"] if selected == "isleap" else ["float"] * 3
        ):
            raise ValueError(f"Unexpected suggestions for {target}")
    return {
        "functions": len(calls),
        "reviews": len(reviewed),
        "revisions": len(catalog["revisions"]),
    }


def verify_only(target, full_raw, focused_raw):
    full = json.loads(full_raw)
    focused = json.loads(focused_raw)
    expected = next(c for c in full["callables"] if c["name"] == full["function"])
    del expected["review"]
    if (
        any(
            focused[k] != full[k]
            for k in ("target", "module", "kind", "function", "selected", "version")
        )
        or focused["callables"] != [expected]
        or focused["modules"]
        or focused["warnings"]
        or len(focused["revisions"]) != (3 if target.startswith("lib1024b.") else 1)
        or any(r not in full["revisions"] for r in focused["revisions"])
    ):
        raise ValueError(f"Unexpected focused output for {target}")
    return {"functions": 1, "reviews": 0, "revisions": len(focused["revisions"])}


def artifact(binary, wheel):
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    with zipfile.ZipFile(wheel) as dist:
        (script,) = [f for f in dist.namelist() if f.endswith(".data/scripts/hug")]
        if digest != hashlib.sha256(dist.read(script)).hexdigest():
            raise ValueError("Installed CLI does not match the supplied wheel.")
    return {
        "binary_sha256": digest,
        "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
    }


def run(wheel, samples, focused=False, baseline=None, bulk=False):
    binary = Path(sysconfig.get_path("scripts")) / "hug"
    report = {
        **artifact(binary, wheel),
        "python": platform.python_version(),
        "kernel": platform.release(),
        "affinity": sorted(os.sched_getaffinity(0)),
        "samples": samples,
        "load_before": os.getloadavg(),
        "results": {},
    }
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        report["tree_sha256"] = generate(root)
        if bulk:
            listings = [
                "lib0001a",
                "calendar",
                "colorsys",
                "lib0128a",
                "lib0129a",
                "lib0128b",
                "lib0129b",
            ]
            commands = {name: ["library", name, "--json"] for name in listings}
        elif focused:
            pairs = [
                "calendar.isleap",
                "colorsys.rgb_to_hsv",
                "math.sqrt",
                "lib1024b.quote0000",
            ]
            commands = {name: ["library", name, "--json"] for name in pairs}
            commands.update(
                {
                    f"only/{name}": ["library", name, "--only", "--json"]
                    for name in pairs
                }
            )
        else:
            commands = {name: ["library", name, "--json"] for name in CASES}
            commands.update({f"text/{name}": ["library", name] for name in CONTROLS})
            commands["version"] = ["--version"]
        if baseline:
            baseline_binary = baseline[0].resolve(strict=True)
            report["baseline"] = artifact(baseline_binary, baseline[1])
            commands.update({f"baseline/{key}": cmd for key, cmd in commands.items()})
        reference = {}
        rng = random.Random(328)
        names = list(commands)
        env = {"HUG_PYTHON": sys.executable}
        for round_index in range(samples + 1):
            rng.shuffle(names)
            for name in names:
                executable = baseline_binary if name.startswith("baseline/") else binary
                command = [executable, *commands[name]]
                start = perf_counter_ns()
                proc = subprocess.run(
                    command,
                    env=env,
                    cwd=root,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    check=True,
                    timeout=20,
                )
                elapsed = perf_counter_ns() - start
                if proc.stderr or (root / "imported").exists():
                    raise ValueError(f"Unexpected stderr or import in {name}")
                if round_index == 0:
                    reference[name] = proc.stdout
                    metrics = verify(name, proc.stdout) if name in CASES else {}
                    report["results"][name] = {
                        **metrics,
                        "bytes": len(proc.stdout),
                        "wall_ns": [],
                    }
                elif proc.stdout != reference[name]:
                    raise ValueError(f"Changed output for {name}")
                else:
                    report["results"][name]["wall_ns"].append(elapsed)
            if round_index == 0 and baseline:
                for key, raw in reference.items():
                    if (
                        key.startswith("baseline/")
                        and raw != reference[key.removeprefix("baseline/")]
                    ):
                        raise ValueError(f"Installed CLIs disagree on {key}")
            if round_index == 0 and focused:
                for target in pairs:
                    key = f"only/{target}"
                    report["results"][key].update(
                        verify_only(target, reference[target], reference[key])
                    )
    for row in report["results"].values():
        ns = sorted(row["wall_ns"])
        row["p50_ms"] = statistics.median(ns) / 1e6
        row["p95_ms"] = ns[math.ceil(0.95 * len(ns)) - 1] / 1e6
    report["load_after"] = os.getloadavg()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--samples", type=int, default=100)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--bulk",
        action="store_true",
        help="Compare JSON listings around the 128-hint cutoff",
    )
    mode.add_argument(
        "--focused", action="store_true", help="Pair qualified catalogs with --only"
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        nargs=2,
        metavar=("CLI", "WHEEL"),
        help="Interleave a second installed CLI, requiring identical output in the same project and interpreter",
    )
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("Use at least one sample")
    print(
        json.dumps(
            run(args.wheel, args.samples, args.focused, args.baseline, args.bulk),
            sort_keys=True,
        )
    )
